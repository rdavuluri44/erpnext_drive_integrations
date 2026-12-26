package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in BackgroundSend.kt. */
class BackgroundSendTest {
    private val me = "a@example.com"
    private val t0 = 1_800_000_000_000L
    private val late = mapOf(BackgroundSend.LATE_SIGNED to "eyJhIjoxfQ", BackgroundSend.LATE_SIGNATURE to "c2ln")
    private val latePayload = ",\"late_signed\":\"eyJhIjoxfQ\",\"late_signature\":\"c2ln\""

    private fun checkIn(id: String = "req-0000000000000001", offline: Boolean = true, online: Boolean = false, tried: Boolean = false, user: String = me) =
        Pending(id, Attendance.CHECK_IN, mapOf("payload" to "{\"request_id\":\"$id\",\"offline\":$offline}"), "Check in at Site A", "own|SITE-A|2026-12-06", "in", user, t0, Outbox.ONE_DAY_MS, tried, online = online)

    private fun checkOut(signed: Boolean = true, offline: Boolean = true) =
        Pending("req-0000000000000002", Attendance.CHECK_OUT, mapOf("payload" to "{\"offline\":$offline" + (if (signed) latePayload else "") + "}"), "Check out", "own|SITE-A|2026-12-06", "out", me, t0 + 1, Outbox.ONE_DAY_MS)

    private fun act(action: String = "start", own: Boolean = true, signed: Boolean = true, id: String = "req-0000000000000003", doc: String = "task|T-1") =
        Pending(id, Tasks.ACT, mapOf("name" to "T-1", "action" to action, "request_id" to id) + (if (signed) late else emptyMap()), "Start: Fix the gate", doc, "act", me, t0 + 2, 7 * Outbox.ONE_DAY_MS, own = own)

    private fun add(responsible: String = me, chat: String? = null, signed: Boolean = true) =
        Pending("req-0000000000000004", Tasks.ADD, mapOf("title" to "Fix", "responsible" to responsible, "chat_room" to chat, "request_id" to "req-0000000000000004") + (if (signed) late else emptyMap()), "New task: Fix", "task|new", "add", me, t0 + 3, 7 * Outbox.ONE_DAY_MS)

    /** A pretend server: each call's answers in turn, by method; every call is noted. */
    private class Server(vararg answers: Pair<String, Reply>) : Transport {
        val calls = mutableListOf<Pair<String, Map<String, String?>>>()
        private val left = answers.groupBy({ it.first }, { it.second }).mapValues { it.value.toMutableList() }.toMutableMap()
        override fun call(method: String, args: Map<String, String?>, trackingId: String): Reply {
            calls += method to args
            return left[method]?.removeFirstOrNull() ?: Reply.NoConnection("none")
        }
    }

    private class Run(val end: PassEnd, val answers: List<JobAnswer>, val tried: List<String>, val dropped: List<String>, val later: List<String>)

    private fun run(items: List<Pending>, server: Transport, now: Long = t0 + 60_000, markOk: Boolean = true): Run {
        val answers = mutableListOf<JobAnswer>()
        val tried = mutableListOf<String>()
        val dropped = mutableListOf<String>()
        val later = mutableListOf<String>()
        // Every copy made at t0 on boot 3; the phone's wall clock now says nothing true (0): only the time since boot ages.
        val copies = items.map { if (it.mark == null) it.copy(mark = ClockMark(t0, 0, 3)) else it }
        val end = BackgroundSend.pass(me, copies, server, ClockMark(0, now - t0, 3), 0, { tried += it.id; markOk }, { answers += it }) { id, forGood ->
            if (forGood) dropped += id else later += id
        }
        return Run(end, answers, tried, dropped, later)
    }

    private fun ok(vararg fields: Pair<String, String?>) = Reply.Answer(200, fields = mapOf(*fields))
    private fun refused(status: Int, code: String) = Reply.Answer(status, "Not this.", mapOf("code" to code))

    @Test
    fun j2_onlyTheCallsTheTokenTakes() {
        assertTrue(BackgroundSend.may(checkIn(), me))
        assertTrue(BackgroundSend.may(checkOut(), me))
        assertTrue(BackgroundSend.may(act("start"), me))
        assertTrue(BackgroundSend.may(act("wait"), me))
        assertTrue(BackgroundSend.may(act("done"), me))
        assertTrue(BackgroundSend.may(add(), me))
        assertFalse("a team mark's outbox item alone (its capture ID): never", BackgroundSend.may(checkIn().copy(method = TeamOffline.SYNC, args = mapOf("capture_id" to "x")), me))
        assertTrue("J20: a team mark's sync as kept", BackgroundSend.may(checkIn().copy(method = TeamOffline.SYNC, args = mapOf("captures" to "[{}]")), me))
        assertFalse("save_capture: the token does not take it (copied, waits for the open app)", BackgroundSend.may(checkIn().copy(method = Attendance.SAVE_CAPTURE), me))
        assertFalse("a step whose proof photo is in its own file", BackgroundSend.may(act().let { it.copy(args = it.args + ("photo_file" to "p1")) }, me))
        for (action in listOf("confirm", "reopen", "cancel", "assign", "move_due")) assertFalse(action, BackgroundSend.may(act(action), me))
        assertFalse("another person's task", BackgroundSend.may(act(own = false), me))
        assertFalse("a task for someone else", BackgroundSend.may(add(responsible = "b@example.com"), me))
        assertFalse("a task made from a chat message", BackgroundSend.may(add(chat = "ROOM-1"), me))
        assertFalse("a decision", BackgroundSend.may(checkIn().copy(method = Approvals.REVIEW), me))
        val server = Server()
        val r = run(listOf(act("cancel")), server)
        assertTrue("never leaves the phone", server.calls.isEmpty())
        assertEquals("a copy it may not send goes", listOf("req-0000000000000003"), r.dropped)
        assertEquals(PassEnd.DONE, r.end)
    }

    /** SD10 (b95, cleanup 3.61): a kept signed decision is never sent by the job, nor copied for it. */
    @Test
    fun sd10_aSignedDecisionIsNeverSentByTheJob() {
        val decision = Pending("req-0000000000000040", OtherApprovals.DECIDE, mapOf("name" to "PE-1", "request_id" to "req-0000000000000040"), SignedDecision.WHAT, "decision|PE-1", "decision|PE-1", me, t0, SignedDecision.RESEND_MS, tried = true, decision = "eyJ1Ijoi.MEUCIQ")
        assertFalse(BackgroundSend.may(decision, me))
        assertFalse("even on a kind the token takes", BackgroundSend.may(checkIn().copy(decision = "eyJ1Ijoi.MEUCIQ"), me))
        assertTrue(BackgroundSend.may(checkIn(), me))
        val server = Server()
        val r = run(listOf(decision), server)
        assertTrue("never sent, not even request_status", server.calls.isEmpty())
        assertEquals(listOf(decision.id), r.dropped)
    }

    @Test
    fun j3_anotherPersonsItemIsNeverSent() {
        assertFalse(BackgroundSend.may(checkIn(user = "b@example.com"), me))
        val server = Server()
        run(listOf(checkIn(user = "b@example.com")), server)
        assertTrue(server.calls.isEmpty())
    }

    @Test
    fun j18_aCheckInOrCheckOutMadeOnlineWaitsForTheOpenApp() {
        assertFalse(BackgroundSend.may(checkIn(offline = false), me))
        assertFalse("its answer was lost: kept minutes, sent by the open app", BackgroundSend.may(checkIn(online = true), me))
        assertFalse(BackgroundSend.may(checkOut(offline = false), me))
    }

    @Test
    fun l3_aLateSaveWithoutItsSignatureWaitsAndHoldsItsDocument() {
        assertFalse(BackgroundSend.may(checkOut(signed = false), me))
        assertFalse(BackgroundSend.may(act(signed = false), me))
        assertFalse(BackgroundSend.may(add(signed = false), me))
        val server = Server("erpnext_drive_integrations.team_tasks.api.act" to ok("ok" to "true"))
        val first = act(signed = false)
        val second = act("done", id = "req-0000000000000009").copy(madeAt = t0 + 10)
        run(listOf(first, second), server)
        assertTrue("I7: the later step of the same task waits with it", server.calls.isEmpty())
    }

    @Test
    fun l2_theLateDocumentPerPrefix() {
        assertEquals(listOf("self-correct", "self-check-out", "task-add", "task-act"), LateSave.entries.map { it.prefix.removePrefix("unformat-late-").removeSuffix("-v1\n") })
        assertEquals(LateSave.SELF_CHECK_OUT, BackgroundSend.late(Attendance.CHECK_OUT))
        assertEquals("device_captured_at", LateSave.SELF_CHECK_OUT.time)
        assertEquals(LateSave.TASK_ACT, BackgroundSend.late(Tasks.ACT, "done"))
        assertNull("a decision is never a late save", BackgroundSend.late(Tasks.ACT, "confirm"))
        assertNull(BackgroundSend.late(Attendance.CHECK_IN))
        val photo = "data:image/jpeg;base64,AAAA"
        val sent = mapOf("name" to "ATT-1", "request_id" to "req-0000000000000005", "made_at" to "2026-12-06T09:00:00+05:30", "clock_offset_s" to 3L, "photo" to photo, "signed" to "x", "signature" to "y")
        val signed = BackgroundSend.lateSigned(LateSave.SELF_CORRECT, sent, me)!!
        val json = String(java.util.Base64.getUrlDecoder().decode(signed), Charsets.UTF_8)
        for (field in listOf("\"name\":\"ATT-1\"", "\"request_id\":\"req-0000000000000005\"", "\"made_at\":\"2026-12-06T09:00:00+05:30\"", "\"clock_offset_s\":3", "\"user\":\"$me\"", "\"photo_sha256\":\"${Attendance.photoSha256(photo)}\"")) assertTrue(field, field in json)
        for (gone in listOf("\"photo\"", "\"signed\"", "\"signature\"", "late_")) assertFalse(gone, gone in json)
        assertFalse("base64url without padding", '=' in signed)
        org.junit.Assert.assertArrayEquals("the key signs the prefix, then the decoded bytes", LateSave.SELF_CORRECT.prefix.toByteArray() + json.toByteArray(), Attendance.signatureInput(signed, LateSave.SELF_CORRECT.prefix))
        val task = BackgroundSend.lateSigned(LateSave.TASK_ACT, mapOf("name" to "T-1", "action" to "start", "request_id" to "req-0000000000000006", "made_at" to "2026-12-06T09:00:00+05:30"), me)!!
        assertTrue("null without a photo", "\"photo_sha256\":null" in String(java.util.Base64.getUrlDecoder().decode(task)))
        assertNull("no request_id: nothing signed", BackgroundSend.lateSigned(LateSave.TASK_ACT, mapOf("made_at" to "x"), me))
        assertNull("no save time: nothing signed", BackgroundSend.lateSigned(LateSave.SELF_CHECK_OUT, mapOf("request_id" to "req-0000000000000007", "made_at" to "x"), me))
        assertNull("a photo that cannot be hashed", BackgroundSend.lateSigned(LateSave.SELF_CORRECT, sent + ("photo" to "not a photo"), me))
        assertNull("past the size limit", BackgroundSend.lateSigned(LateSave.TASK_ADD, mapOf("request_id" to "req-0000000000000008", "made_at" to "x", "description" to "d".repeat(9000)), me))
        assertEquals(mapOf("late_signed" to signed, "late_signature" to "AQI"), BackgroundSend.lateFields(signed, byteArrayOf(1, 2)))
    }

    /**
     * b97: an offline check-out kept as the screen keeps it (its fields, the late document, the key's signature over the
     * prefix and that document's bytes, both late fields inside `payload`) is sent by the job, and what leaves verifies
     * as the owner's `_late_check` verifies it.
     */
    @Test
    fun b97_theJobSendsALateSignedCheckOut() {
        val pair = java.security.KeyPairGenerator.getInstance("EC").apply { initialize(java.security.spec.ECGenParameterSpec("secp256r1")) }.generateKeyPair()
        val fields = Attendance.offlineCheckOutFields("FAE-1", PlaceRead.Fix(17.0, 78.0, 8.0, java.time.LocalDateTime.of(2026, 12, 6, 17, 55)), "req-0000000000000002", -3, java.time.LocalDateTime.of(2026, 12, 6, 18, 0))
        val document = BackgroundSend.lateSigned(LateSave.SELF_CHECK_OUT, fields, me)!!
        val signature = java.security.Signature.getInstance("SHA256withECDSA").run {
            initSign(pair.private)
            update(Attendance.signatureInput(document, LateSave.SELF_CHECK_OUT.prefix)!!)
            sign()
        }
        val item = checkOut().copy(args = Attendance.payload(fields + BackgroundSend.lateFields(document, signature)))
        assertTrue(BackgroundSend.may(item, me))
        val server = Server(Attendance.CHECK_OUT to ok("name" to "FAE-1"))
        val r = run(listOf(item), server)
        assertEquals(Outcome.SAVED, r.answers.single().outcome)
        val payload = server.calls.single { it.first == Attendance.CHECK_OUT }.second.getValue("payload")!!
        fun field(name: String) = Regex("\"$name\":\"([A-Za-z0-9_-]+)\"").find(payload)!!.groupValues[1]
        assertEquals(document, field(BackgroundSend.LATE_SIGNED))
        val raw = java.util.Base64.getUrlDecoder().decode(field(BackgroundSend.LATE_SIGNED))
        val verifier = java.security.Signature.getInstance("SHA256withECDSA").apply { initVerify(pair.public); update("unformat-late-self-check-out-v1\n".toByteArray() + raw) }
        assertTrue("prefix, newline, the exact bytes of late_signed", verifier.verify(java.util.Base64.getUrlDecoder().decode(field(BackgroundSend.LATE_SIGNATURE))))
        val json = String(raw, Charsets.UTF_8)
        for (needed in listOf("\"request_id\":\"req-0000000000000002\"", "\"offline\":true", "\"device_captured_at\":\"", "\"user\":\"$me\"", "\"photo_sha256\":null")) assertTrue(needed, needed in json)
    }

    @Test
    fun j5_aTriedItemIsAskedFirst() {
        val status = Requests.STATUS
        val done = run(listOf(checkIn(tried = true)), Server(status to ok("received" to "true", "state" to "done", "keep_days" to "90")))
        assertEquals(listOf(JobAnswer.Kind.HAD_IT), done.answers.map { it.kind })
        val waiting = run(listOf(checkIn(tried = true)), Server(status to ok("received" to "true", "state" to "in_progress", "keep_days" to "90")))
        assertEquals(PassEnd.AGAIN, waiting.end)
        assertTrue(waiting.answers.isEmpty())
        val server = Server(status to ok("received" to "false", "state" to "not_received", "keep_days" to "90"), Attendance.CHECK_IN to ok("name" to "ATT-1"))
        val sent = run(listOf(checkIn(tried = true)), server)
        assertEquals(listOf(Requests.STATUS, Attendance.CHECK_IN), server.calls.map { it.first })
        assertEquals("sent unchanged", checkIn().args, server.calls[1].second)
        assertEquals(listOf(JobAnswer.Kind.ANSWERED), sent.answers.map { it.kind })
    }

    @Test
    fun j6_savedOrARepeatIsAnsweredSent() {
        val r = run(listOf(checkIn()), Server(Attendance.CHECK_IN to ok("name" to "ATT-1", "repeated" to "true")))
        assertEquals(listOf("req-0000000000000001"), r.tried)
        assertEquals(Outcome.SAVED, r.answers.single().outcome)
        assertEquals(PassEnd.DONE, r.end)
        assertEquals("Sent: Check in at Site A.", BackgroundSend.told(r.answers.single(), checkIn()).sentence)
    }

    @Test
    fun j7_aRefusalByARuleIsAnsweredWithItsCode() {
        val r = run(listOf(checkIn()), Server(Attendance.CHECK_IN to refused(417, "already_checked_in")))
        val answer = r.answers.single()
        assertEquals(JobAnswer.Kind.ANSWERED, answer.kind)
        assertEquals("already_checked_in", answer.code)
        assertEquals(Outbox.settle(checkIn(), SaveResult(Outcome.REFUSED, "Not this.", Trace("t", "", 0, emptyList())), "already_checked_in"), Settled.Done(BackgroundSend.told(answer, checkIn())))
        val task = run(listOf(act()), Server(Tasks.ACT to ok("ok" to "false", "code" to "changed", "message" to "Changed.")))
        assertEquals("a task's ok: false is a refusal", "changed", task.answers.single().code)
    }

    @Test
    fun j8_inProgressAServerFailureOrNoAnswerIsAskedAgainLater() {
        for (reply in listOf(refused(409, "in_progress"), Reply.Answer(500), Reply.NoConnection("none", sent = true))) {
            val r = run(listOf(checkIn(), act()), Server(Attendance.CHECK_IN to reply, Tasks.ACT to ok("ok" to "true")))
            assertEquals(reply.toString(), PassEnd.AGAIN, r.end)
            assertFalse("never answered", r.answers.any { it.id == "req-0000000000000001" })
        }
    }

    /** The question before a resend is answered by a busy server, a gateway or a page: the item waits, so the job comes back. */
    @Test
    fun j8_anUnreadableAnswerToTheQuestionIsAskedAgainLater() {
        for (reply in listOf(Reply.Answer(500), Reply.Answer(502), Reply.Answer(503), Reply.Answer(429), Reply.Answer(404), ok("value" to "x"))) {
            val server = Server(Requests.STATUS to reply, Tasks.ACT to ok("ok" to "true"))
            val r = run(listOf(checkIn(tried = true), act()), server)
            assertEquals(reply.toString(), PassEnd.AGAIN, r.end)
            assertEquals("asked once a pass, never sent on such an answer", listOf(Requests.STATUS, Tasks.ACT), server.calls.map { it.first })
            assertEquals("only the other item is answered", listOf("req-0000000000000003"), r.answers.map { it.id })
            assertTrue("its copy stays", r.dropped.isEmpty())
        }
    }

    @Test
    fun j9_theTokenNoLongerTakenEndsTheBackgroundSending() {
        for (reply in listOf(refused(401, "send_token_invalid"), refused(403, "phone_only"), refused(403, "key_suspended"), Reply.Answer(401), Reply.Answer(302))) {
            val r = run(listOf(checkIn(), act()), Server(Attendance.CHECK_IN to reply, Tasks.ACT to ok("ok" to "true")))
            assertEquals(reply.toString(), PassEnd.TOKEN_ENDED, r.end)
            assertTrue("nothing answered: the open app sends it", r.answers.isEmpty())
        }
        assertEquals(PassEnd.TOKEN_ENDED, run(listOf(checkIn(tried = true)), Server(Requests.STATUS to refused(401, "send_token_invalid"))).end)
    }

    @Test
    fun l6_aRefusedSignatureOrSendOnlyLeavesItForTheOpenApp() {
        for (code in listOf("signature_needed", "signature_invalid", "signature_mismatch", "send_only")) {
            val r = run(listOf(act(), checkIn()), Server(Tasks.ACT to ok("ok" to "false", "code" to code), Attendance.CHECK_IN to ok("name" to "ATT-1")))
            assertEquals("$code: refused for good: its copy goes (the open app sends its sealed item)", listOf("req-0000000000000003"), r.dropped)
            assertEquals("the other item still goes", listOf("req-0000000000000001"), r.answers.map { it.id })
        }
    }

    @Test
    fun j19_theKeyCheckUnavailableIsAskedAgainLater() {
        val r = run(listOf(checkOut()), Server(Attendance.CHECK_OUT to refused(503, "key_check_unavailable")))
        assertEquals(PassEnd.AGAIN, r.end)
        assertTrue(r.answers.isEmpty())
        assertTrue(r.dropped.isEmpty())
    }

    @Test
    fun j10_tooOldIsNotSent() {
        val server = Server()
        val r = run(listOf(checkIn()), server, now = t0 + Outbox.ONE_DAY_MS + 1)
        assertTrue(server.calls.isEmpty())
        assertTrue("never answered too old by the job: the open app decides", r.answers.isEmpty())
        assertEquals("its copy goes for good", listOf("req-0000000000000001"), r.dropped)
        assertEquals("a store that cannot be written stops the pass", PassEnd.STOPPED, run(listOf(checkIn()), Server(), markOk = false).end)
    }

    /** J10 (Opus review of 3a36a0bd): every copy is aged first, even one held behind another or one the job may not send. */
    @Test
    fun j10b_everyCopyIsAgedFirst() {
        val old = t0 + Outbox.ONE_DAY_MS + 1
        val heldBehind = checkIn(id = "req-0000000000000011", offline = false).copy(madeAt = t0 - 1)
        val r = run(listOf(heldBehind, checkIn().copy(madeAt = t0)), Server(), now = old)
        assertEquals(listOf("req-0000000000000011", "req-0000000000000001"), r.dropped)
        assertTrue(r.answers.isEmpty())
        val tried = run(listOf(checkIn(tried = true)), Server(), now = old)
        assertEquals("tried: the open app asks request_status first; only its copy goes", listOf("req-0000000000000001"), tried.dropped)
        assertTrue(tried.answers.isEmpty())
        // Judged by the time since boot since the copy was made, not the wall clock (moved back here).
        val made = ClockMark(t0, 1_000, 3)
        val copy = checkIn().copy(mark = made)
        assertEquals(t0 + Outbox.ONE_DAY_MS, BackgroundSend.ageNow(copy, ClockMark(t0 - 99_999, 1_000 + Outbox.ONE_DAY_MS, 3)))
        assertNull("after a restart: not judged by the job", BackgroundSend.ageNow(copy, ClockMark(5, 10, 4)))
        assertNull("an unknown boot", BackgroundSend.ageNow(copy.copy(mark = ClockMark(t0, 1_000, -1)), ClockMark(t0, 2_000, -1)))
        assertNull("no clocks", BackgroundSend.ageNow(checkIn(), ClockMark(t0, 2_000, 3)))
    }

    /** J11 (recheck of 04e0ff7d): a copy made before a restart is not sent and goes, not for good (the open app copies it again). */
    @Test
    fun j11_aCopyFromBeforeARestartGoesNotForGood() {
        val server = Server()
        val r = run(listOf(checkIn().copy(mark = ClockMark(t0, 0, 2)), checkIn(id = "req-0000000000000009").copy(mark = ClockMark(t0, 0, -1))), server)
        assertTrue(server.calls.isEmpty())
        assertEquals(listOf("req-0000000000000001", "req-0000000000000009"), r.later)
        assertTrue(r.dropped.isEmpty())
        assertTrue(r.answers.isEmpty())
    }

    /** J20 (B2): a team mark refused for good: its copy goes; a revoked phone sends no other team mark. */
    @Test
    fun j20_aTeamMarkRefusedForGoodLosesItsCopy() {
        fun mark(id: String) = checkIn(id = id).copy(method = TeamOffline.SYNC, args = mapOf("captures" to "[{}]"), doc = "team|$id")
        val refused = run(listOf(mark("m1")), Server(TeamOffline.SYNC to refused(417, "attempt_too_old")))
        assertEquals(listOf("m1"), refused.dropped)
        val revoked = Server(TeamOffline.SYNC to refused(403, "phone_revoked"))
        val r = run(listOf(mark("m1"), mark("m2").copy(madeAt = t0 + 5)), revoked)
        assertEquals("one call only", 1, revoked.calls.size)
        assertEquals(listOf("m1", "m2"), r.dropped)
    }

    @Test
    fun n1_theTokenIsReadStrictlyAndAskedAgainAfterADay() {
        val token = "A".repeat(43)
        val kept = BackgroundSend.issued(mapOf("token" to token, "header" to BackgroundSend.HEADER, "expires_at" to "2026-12-13 09:00:00"), me, t0)
        assertNotNull(kept)
        assertNull("another header", BackgroundSend.issued(mapOf("token" to token, "header" to "Authorization"), me, t0))
        assertNull("not base64url", BackgroundSend.issued(mapOf("token" to "a b".repeat(10), "header" to BackgroundSend.HEADER), me, t0))
        assertNull("too short", BackgroundSend.issued(mapOf("token" to "abc", "header" to BackgroundSend.HEADER), me, t0))
        assertNull("no token", BackgroundSend.issued(mapOf("header" to BackgroundSend.HEADER), me, t0))
        assertTrue(BackgroundSend.issueDue(null, me, t0))
        assertFalse(BackgroundSend.issueDue(kept, me, t0 + 1_000))
        assertTrue("a day old", BackgroundSend.issueDue(kept, me, t0 + BackgroundSend.REISSUE_MS))
        assertTrue("another person", BackgroundSend.issueDue(kept, "b@example.com", t0 + 1_000))
        assertTrue("the clock went back", BackgroundSend.issueDue(kept, me, t0 - 1))
    }

    @Test
    fun u1_eachAnswerBecomesTheOpenAppsToldLine() {
        val item = checkIn()
        assertEquals(Told(item.id, Outbox.doneWords(item), true), BackgroundSend.told(JobAnswer(item.id, JobAnswer.Kind.HAD_IT), item))
        // Only the code is kept under the key without a fingerprint: the line is the app's own, never the server's words.
        val refusal = BackgroundSend.told(JobAnswer(item.id, JobAnswer.Kind.ANSWERED, Outcome.NOT_ALLOWED, null), item)
        assertFalse(refusal.ok)
        assertTrue(refusal.sentence, refusal.sentence.startsWith("Not accepted: Check in at Site A."))
    }
}
