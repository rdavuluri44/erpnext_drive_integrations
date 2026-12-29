package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in Outbox.kt (I1-I8, OB1-OB7) and one per class of the C rows. */
class OutboxTest {
    private val t0 = 1_800_000_000_000L
    private fun item(id: String = "req-0000000000000001", doc: String = "own|SITE-A|2026-12-06", at: Long = t0, user: String = "a@example.com", limit: Long? = Outbox.ONE_DAY_MS, method: String = Attendance.CHECK_IN) =
        Pending(id, method, mapOf("payload" to "{\"request_id\":\"$id\"}"), "Check in at Site A", doc, "in|SITE-A|2026-12-06", user, at, limit)

    private fun result(outcome: Outcome, sentence: String = "x") = SaveResult(outcome, sentence, Trace("t", "a", 0, emptyList()))

    @Test
    fun i1_theItemKeepsTheIdItWasMadeWith() {
        val one = item()
        assertEquals("req-0000000000000001", one.id)
        assertEquals("the request ID is inside what is sent, the same one", true, one.args.getValue("payload")!!.contains(one.id))
    }

    @Test
    fun i2_whatIsKeptIsExactlyWhatIsSent() {
        val args = mapOf("payload" to "{\"a\":1}")
        val kept = item().copy(args = args)
        assertTrue("kept as given, never rebuilt", kept.args === args)
    }

    @Test
    fun i3_aRetryIsTheSameIdAndContent() {
        val first = item()
        val again = first.copy(tried = true)
        assertEquals(first.id, again.id)
        assertEquals(first.args, again.args)
    }

    @Test
    fun i4_askBeforeResending() {
        assertEquals(NextStep.TAKE_THE_FIRST_ANSWER, RequestStatus(true, RequestProgress.DONE, 90).next)
        assertEquals(NextStep.ASK_AGAIN_LATER, RequestStatus(true, RequestProgress.IN_PROGRESS, 90).next)
        assertEquals(NextStep.SEND_AGAIN_UNCHANGED, RequestStatus(false, RequestProgress.NOT_RECEIVED, 90).next)
        assertEquals("Sent: Check in at Site A. The company system already had it.", Outbox.doneWords(item()))
    }

    @Test
    fun i5_keptIsNeverSent() {
        assertFalse(Outbox.KEPT.contains("Sent"))
        assertTrue(Outbox.KEPT.startsWith("Saved on this phone."))
        assertTrue("a sent item is never called approved", Outbox.settle(item(), result(Outcome.SAVED), null).let { (it as Settled.Done).told.sentence == "Sent: Check in at Site A." })
    }

    @Test
    fun i6_theLineAndTheWord() {
        assertEquals("Saved on this phone, 2 waiting to send.", Outbox.line(2))
        assertEquals("Waiting to send", Outbox.WAITING)
        // OF-1 (the owner, 6 Dec): an offline check-in says by when it must reach the server (capture + 24 h).
        val utc = java.time.ZoneOffset.UTC
        val made = java.time.LocalDateTime.ofInstant(java.time.Instant.ofEpochMilli(t0), utc)
        val words = Outbox.waitingWords(item(), utc, made)
        assertEquals("Waiting to send: Check in at Site A. Send by " + Format.dateTime(made.plusDays(1), made) + ".", words)
        assertEquals("no limit, no time", "Waiting to send: Check in at Site A.", Outbox.waitingWords(item(limit = null), utc, made))
    }

    @Test
    fun i7_oneDocumentInTheOrderItWasMade() {
        val later = item(id = "req-0000000000000002", at = t0 + 5)
        val first = item(at = t0)
        assertEquals(listOf(first, later), Outbox.order(listOf(later, first), "a@example.com"))
        assertEquals("own|SITE-A|2026-12-06", Outbox.ownDoc("SITE-A", java.time.LocalDate.of(2026, 12, 6)))
        assertEquals("task|TT-1", Outbox.taskDoc("TT-1"))
    }

    @Test
    fun i8_tooOldIsNotSentAndThePersonIsToldWhatToDo() {
        val own = item()
        assertFalse(Outbox.tooOld(own, t0 + Outbox.ONE_DAY_MS - 1, 90))
        assertTrue("an offline check-in: one day", Outbox.tooOld(own, t0 + Outbox.ONE_DAY_MS, 90))
        val task = item(method = Tasks.ADD, limit = null)
        assertFalse(Outbox.tooOld(task, t0 + 89 * Outbox.ONE_DAY_MS, 90))
        assertTrue("anything else: the server's keep_days", Outbox.tooOld(task, t0 + 90 * Outbox.ONE_DAY_MS, 90))
        assertFalse("a clock set back is not past", Outbox.tooOld(own, t0 - 5_000, 90))
        assertEquals("Check in at Site A: saved on this phone too long ago, so it was not sent. Ask your approver to record the day.", Outbox.tooOldWords(own))
        assertTrue(Outbox.tooOldWords(task).endsWith("Do it again."))
    }

    @Test
    fun i8_theLimitRunsOnTheCorrectedTime() {
        // Made when the server was 100 s ahead; now it is 40 s ahead (the phone's clock moved on 60 s): the line moves too.
        val own = item().copy(offsetS = 100)
        assertEquals(t0 + 60_000 + Outbox.ONE_DAY_MS, Outbox.deadline(own, 40))
        assertFalse(Outbox.tooOld(own, t0 + 60_000 + Outbox.ONE_DAY_MS - 1, 90, 40))
        assertTrue(Outbox.tooOld(own, t0 + 60_000 + Outbox.ONE_DAY_MS, 90, 40))
        assertEquals("no offset now: the one then", t0 + Outbox.ONE_DAY_MS, Outbox.deadline(own, null))
        assertNull(Outbox.deadline(item(limit = null), 40))
        val utc = java.time.ZoneOffset.UTC
        val made = java.time.LocalDateTime.ofInstant(java.time.Instant.ofEpochMilli(t0), utc)
        assertEquals("Waiting to send: Check in at Site A. Send by " + Format.dateTime(made.plusDays(1).plusMinutes(1), made) + ".", Outbox.waitingWords(own, utc, made, 40))
    }

    @Test
    fun ob8_aLostOnlineCheckInIsKeptOnlyItsPlacesMinutes() {
        assertEquals(5 * 60_000L, Outbox.onlineLimitMs(5))
        assertEquals("without the setting: 10 minutes", 10 * 60_000L, Outbox.onlineLimitMs(null))
        val lost = item().copy(online = true, limitMs = Outbox.onlineLimitMs(5))
        assertTrue(Outbox.tooOld(lost, t0 + 5 * 60_000L, 90))
        assertEquals("Check in at Site A: no answer came in time, so it was not sent again. Check in again.", Outbox.tooOldWords(lost))
        assertEquals("Check out at Site A: no answer came in time, so it was not sent again. Check out again.", Outbox.tooOldWords(lost.copy(method = Attendance.CHECK_OUT, what = "Check out at Site A")))
    }

    /** OB14 (b90): a team mark kept online: its own words (a draft, never "sent"), its minutes, its last call, its refusals. */
    @Test
    fun ob14_aTeamMarkKeptOnlineHasItsOwnWordsAndMinutes() {
        val at = ClockMark(t0, 50_000, 3)
        val mark = item().copy(method = Attendance.SAVE_CAPTURE, what = "Worker One: present, Site A", online = true, limitMs = Outbox.onlineLimitMs(10), mark = at)
        assertEquals("Worker One: present, Site A: the company had paused this app or was busy, so it was not taken in time. Mark the worker again.", Outbox.tooOldWords(mark))
        assertEquals("Worker One: present, Site A: no answer came in time, so it was not tried again. Mark the worker again.", Outbox.tooOldWords(mark.copy(tried = true)))
        assertEquals("Saved as a draft: Worker One: present, Site A. Not sent for approval yet. The company system already had it.", Outbox.doneWords(mark))
        assertEquals("Worker One: present, Site A: it may already be saved. Look at the team list before you mark again.", Outbox.maybeSavedWords(mark))
        val saved = Outbox.settle(mark, result(Outcome.SAVED), null) as Settled.Done
        assertEquals("Saved as a draft: Worker One: present, Site A. Not sent for approval yet.", saved.told.sentence)
        assertEquals(9 * 60_000L, Outbox.lastCallInMs(mark, at))
        assertTrue("a refusal the app has words for clears it", Outbox.lasting(Attendance.SAVE_CAPTURE, "outside_fence"))
        assertFalse("an unknown code keeps it", Outbox.lasting(Attendance.SAVE_CAPTURE, "something_new"))
        assertTrue("a plain refusal without a code (service.capture) is final", Outbox.lasting(Attendance.SAVE_CAPTURE, null, framed = true))
        assertFalse("b110 (Opus): a gateway's page or a proxy's code-less refusal keeps it", Outbox.lasting(Attendance.SAVE_CAPTURE, null))
        assertFalse("not for a check-in (a gateway's page)", Outbox.lasting(Attendance.CHECK_IN, null))
    }

    /** OB12 (b56 review B1): an own online check-in or check-out goes at the latest a minute before its minutes end. */
    @Test
    fun ob12_anOnlineCheckInGoesAMinuteBeforeItsMinutesEndWhateverAHoldSays() {
        val at = ClockMark(t0, 50_000, 3)
        val lost = item().copy(online = true, limitMs = Outbox.onlineLimitMs(10), mark = at)
        assertEquals(9 * 60_000L, Outbox.lastCallInMs(lost, at))
        assertEquals(0L, Outbox.lastCallInMs(lost, at.copy(sinceBootMs = at.sinceBootMs + 9 * 60_000L)))
        assertEquals(0L, Outbox.lastCallInMs(lost, at.copy(sinceBootMs = at.sinceBootMs + 9 * 60_000L + 30_000)))
        assertNull("past its minutes: OB8 settles it", Outbox.lastCallInMs(lost, at.copy(sinceBootMs = at.sinceBootMs + 10 * 60_000L)))
        assertEquals(0L, Outbox.lastCallInMs(lost.copy(method = Attendance.CHECK_OUT), at.copy(sinceBootMs = at.sinceBootMs + 9 * 60_000L)))
        assertNull("an offline item has its day", Outbox.lastCallInMs(lost.copy(online = false), at))
        assertNull("a task step is no check-in", Outbox.lastCallInMs(lost.copy(method = Tasks.ACT), at))
    }

    /** OB8 (re-review 6): the minutes run on the time since boot; a wall clock set back keeps nothing longer. */
    @Test
    fun ob8_theMinutesOfALostOnlineItemRunOnTheTimeSinceBoot() {
        val at = ClockMark(1_000_000, 50_000, 3)
        val lost = item().copy(online = true, limitMs = Outbox.onlineLimitMs(5), mark = at)
        assertFalse(Outbox.onlinePast(lost, ClockMark(1_000_000 + 60_000, 50_000 + 60_000, 3)))
        assertTrue("the wall clock set back an hour changes nothing", Outbox.onlinePast(lost, ClockMark(1_000_000 - 3_600_000, 50_000 + 5 * 60_000, 3)))
        assertFalse("the wall clock set forward changes nothing", Outbox.onlinePast(lost, ClockMark(1_000_000 + 3_600_000, 50_000 + 60_000, 3)))
        assertTrue("a restart: asked about, not kept longer", Outbox.onlinePast(lost, ClockMark(1_000_000 + 60_000, 1_000, 4)))
        assertTrue("the time since boot went back", Outbox.onlinePast(lost, ClockMark(1_000_000 + 60_000, 40_000, 3)))
        assertTrue("no mark", Outbox.onlinePast(lost.copy(mark = null), ClockMark(1_000_000, 50_000, 3)))
    }

    /** OB8 with `in_progress` (re-check of dc4cfe4d): closed only when surely past within one boot; else it waits. */
    @Test
    fun ob8_stillBeingSavedIsClosedOnlyWhenSurelyPastItsMinutes() {
        val lost = item().copy(online = true, limitMs = Outbox.onlineLimitMs(5), mark = ClockMark(1_000_000, 50_000, 3))
        assertFalse(Outbox.busyPast(lost, ClockMark(0, 50_000 + 60_000, 3)))
        assertTrue(Outbox.busyPast(lost, ClockMark(0, 50_000 + 5 * 60_000, 3)))
        assertTrue("a known restart: closed, so the day's next item can go", Outbox.busyPast(lost, ClockMark(0, 1_000, 4)))
        assertFalse("the time since boot went back: it waits", Outbox.busyPast(lost, ClockMark(0, 40_000, 3)))
        assertFalse("no mark: it waits", Outbox.busyPast(lost.copy(mark = null), ClockMark(0, 50_000 + 9 * 60_000, 3)))
        val noBoot = lost.copy(mark = ClockMark(1_000_000, 50_000, -1))
        assertFalse("no boot count: not past after one minute", Outbox.busyPast(noBoot, ClockMark(0, 50_000 + 60_000, -1)))
        assertTrue("no boot count: judged on the time since boot", Outbox.busyPast(noBoot, ClockMark(0, 50_000 + 5 * 60_000, -1)))
        assertEquals("This check-in may already be saved. Look at My days before you check in again.", Outbox.maybeSavedWords(lost))
        assertEquals("This check-out may already be saved. Look at My days before you check out again.", Outbox.maybeSavedWords(lost.copy(method = Attendance.CHECK_OUT)))
        // OB11 (b78): a late save still being saved, in a task's words.
        assertEquals("New task: Fix the gate: it may already be saved. Look at the task before you do it again.", Outbox.maybeSavedWords(lost.copy(method = Tasks.ADD, what = "New task: Fix the gate")))
        assertEquals("Correct my day: it may already be saved. Look at My days before you do it again.", Outbox.maybeSavedWords(lost.copy(method = "erpnext_drive_integrations.custom_hr.api.self_correct", what = "Correct my day")))
        assertTrue(Tasks.ADD in Outbox.LATE_SAVES && Tasks.ACT in Outbox.LATE_SAVES && Attendance.CHECK_IN !in Outbox.LATE_SAVES)
    }

    @Test
    fun ob13_theNoAnswerPageSaysItWaitsThenWhenItWasMade() {
        Format.use("dd-MMM-yy", "24h")
        val made = java.time.LocalDateTime.of(2026, 11, 30, 8, 57, 41)
        assertEquals("Check-in waiting for signal. It will send by itself.", Outbox.lostWaitingWords(Attendance.CHECK_IN, online = false))
        assertEquals("Check-out waiting for signal. It will send by itself.", Outbox.lostWaitingWords(Attendance.CHECK_OUT, online = false))
        assertEquals("Check-in waiting. It will send by itself.", Outbox.lostWaitingWords(Attendance.CHECK_IN, online = true))
        assertEquals("Check-out waiting. It will send by itself.", Outbox.lostWaitingWords(Attendance.CHECK_OUT, online = true))
        assertEquals("Check-in sent (made at 08:57).", Outbox.lostSentWords(Attendance.CHECK_IN, made))
        assertEquals("Check-out sent (made at 08:57).", Outbox.lostSentWords(Attendance.CHECK_OUT, made))
    }

    @Test
    fun ob9_anOfflineCheckInTrustsThePhonesClockOnlySinceTheLastAnswer() {
        val at = ClockMark(1_000_000, 50_000, 3)
        assertNull(Outbox.clockTrouble(at, ClockMark(1_000_000 + 3_600_000, 50_000 + 3_600_000, 3)))
        assertNull("2 minutes of drift", Outbox.clockTrouble(at, ClockMark(1_000_000 + 3_600_000 + 120_000, 50_000 + 3_600_000, 3)))
        assertEquals(Outbox.CLOCK_CHANGED, Outbox.clockTrouble(at, ClockMark(1_000_000 + 3_600_000 + 120_001, 50_000 + 3_600_000, 3)))
        assertEquals("set back", Outbox.CLOCK_CHANGED, Outbox.clockTrouble(at, ClockMark(1_000_000 - 3_600_000, 50_000 + 3_600_000, 3)))
        assertEquals(Outbox.CLOCK_RESTARTED, Outbox.clockTrouble(at, ClockMark(1_000_000, 50_000, 4)))
        assertEquals(Outbox.CLOCK_RESTARTED, Outbox.clockTrouble(at, ClockMark(1_000_000, 40_000, 3)))
        assertEquals("a boot count the phone does not give", Outbox.CLOCK_RESTARTED, Outbox.clockTrouble(at.copy(boot = -1), ClockMark(1_000_000, 60_000, -1)))
        assertEquals("no mark of the last answer: not trusted", Outbox.CLOCK_RESTARTED, Outbox.clockTrouble(null, ClockMark(1_000_000, 60_000, 3)))
        // The caller's own words, picked by which check failed (a task's late save says its own).
        assertEquals(Outbox.TASK_CLOCK_CHANGED, Outbox.clockTrouble(at, ClockMark(1_000_000 + 3_600_000 + 120_001, 50_000 + 3_600_000, 3), Outbox.TASK_CLOCK_CHANGED, Outbox.TASK_CLOCK_RESTARTED))
        assertEquals(Outbox.TASK_CLOCK_RESTARTED, Outbox.clockTrouble(at, ClockMark(1_000_000, 50_000, 4), Outbox.TASK_CLOCK_CHANGED, Outbox.TASK_CLOCK_RESTARTED))
        assertEquals("1 thing saved on this phone and not sent was erased.", Outbox.erasedWords(1))
        assertEquals("3 things saved on this phone and not sent were erased.", Outbox.erasedWords(3))
        assertEquals("What this phone had saved to send later could not be read and was erased. Some of it may not have been sent.", Outbox.erasedWords(Outbox.UNCOUNTED))
    }

    @Test
    fun ob1_anotherPersonsItemIsNeverSent() {
        assertEquals(emptyList<Pending>(), Outbox.order(listOf(item(user = "b@example.com")), "a@example.com"))
        assertEquals(emptyList<Pending>(), Outbox.order(listOf(item()), null))
    }

    @Test
    fun ob2_savedOrARepeatIsToldAndCleared() {
        val done = Outbox.settle(item(), result(Outcome.SAVED, SAVED_BEFORE), null) as Settled.Done
        assertTrue(done.told.ok)
        assertEquals("req-0000000000000001", done.told.id)
        assertTrue(Outbox.settle(item(), result(Outcome.STORED_DIFFERENTLY), null) is Settled.Done)
    }

    @Test
    fun ob3_aRefusalIsToldInTheScreensOwnWordsAndCleared() {
        val refused = Outbox.settle(item(), result(Outcome.REFUSED, "server words"), "offline_too_old") as Settled.Done
        assertFalse(refused.told.ok)
        assertEquals("Not accepted: Check in at Site A. This was saved too long ago and is no longer accepted. Ask your approver to record the day.", refused.told.sentence)
        assertFalse((Outbox.settle(item(), result(Outcome.NOT_ALLOWED, "You are not allowed to do this."), "not_allowed") as Settled.Done).told.ok)
        assertTrue("a task's known code", Outbox.settle(item(method = Tasks.ACT), result(Outcome.REFUSED), "changed") is Settled.Done)
        assertTrue("a late save's code", Outbox.settle(item(method = Tasks.ADD), result(Outcome.REFUSED), "too_old_to_save") is Settled.Done)
        assertTrue("a request ID code", Outbox.settle(item(), result(Outcome.REFUSED), "request_id_mismatch") is Settled.Done)
        assertEquals(RefusalCode.CHANGED.sentence, Outbox.refusalWords(Tasks.ACT, "changed", "x"))
        assertEquals("The step took too long. Nothing was recorded. Check in again: you get a new step.", Outbox.refusalWords(Attendance.CHECK_IN, "cue_expired", "x"))
        assertEquals("the Saver's own sentence elsewhere", "x", Outbox.refusalWords(Attendance.SUBMIT, "anything", "x"))
    }

    /**
     * b107: a check-in kept earlier on a phone without the person's key, refused `phone_only` when sent (a 417 or a
     * 403): cleared and told plainly that nothing was recorded, never left waiting.
     */
    @Test
    fun b107_aKeptCheckInRefusedForTheMissingKeyIsToldAndCleared() {
        for (outcome in listOf(Outcome.REFUSED, Outcome.NOT_ALLOWED)) {
            val done = Outbox.settle(item(), result(outcome, "Only from the key phone."), "phone_only") as Settled.Done
            assertFalse(done.told.ok)
            assertEquals("Not accepted: Check in at Site A. Check in only from the phone that holds your sign-in key. Nothing was recorded.", done.told.sentence)
        }
        // The background job's answer (no sentence of its own) says the same.
        val job = BackgroundSend.told(JobAnswer(item().id, JobAnswer.Kind.ANSWERED, Outcome.NOT_ALLOWED, "phone_only"), item())
        assertEquals("Not accepted: Check in at Site A. Check in only from the phone that holds your sign-in key. Nothing was recorded.", job.sentence)
        // b109: a kept check-out in the check-out's own words.
        val out = Outbox.settle(item(method = Attendance.CHECK_OUT), result(Outcome.NOT_ALLOWED), "phone_only") as Settled.Done
        assertEquals("Not accepted: Check in at Site A. Check out only from the phone that holds your sign-in key. Nothing was recorded.", out.told.sentence)
    }

    @Test
    fun ob4_inProgressOrAServerFailureKeepsItAndItsDocumentWaits() {
        assertEquals(Settled.Keep(stop = false), Outbox.settle(item(), result(Outcome.REFUSED), "in_progress"))
        assertEquals(Settled.Keep(stop = false), Outbox.settle(item(), result(Outcome.SERVER_FAILED), null))
        // Refused as not safe: kept, and the pass stops (every other item would be refused the same way).
        assertEquals(Settled.Keep(stop = true), Outbox.settle(item(), result(Outcome.SERVER_FAILED, UNSAFE).copy(unsafe = true), null))
    }

    @Test
    fun ob10_aRefusalWithoutTheServersLastingCodeKeepsIt() {
        val waits = Settled.Keep(stop = false, soon = false)
        // A gateway's answer without a code: a 404 during a deploy, 408, 413 (a large selfie), 425, a 403 page.
        for (outcome in listOf(Outcome.REFUSED, Outcome.NOT_ALLOWED)) assertEquals(waits, Outbox.settle(item(), result(outcome), null))
        assertEquals("a code this app does not know", waits, Outbox.settle(item(), result(Outcome.REFUSED), "something_new"))
        assertEquals("an unknown code for a task", waits, Outbox.settle(item(method = Tasks.ACT), result(Outcome.REFUSED), "outside_fence"))
        for (code in listOf("rate_limited", "limit_reached", "key_check_unavailable", "engine_off", "engine_failed", "not_signed_in")) {
            assertEquals("passing: $code", waits, Outbox.settle(item(), result(Outcome.REFUSED), code))
        }
        assertFalse(Outbox.lasting(Attendance.CHECK_IN, null))
        assertTrue(Outbox.lasting(Attendance.CHECK_IN, "already_checked_in"))
        assertFalse("another method: kept until its age limit", Outbox.lasting(Attendance.SUBMIT, "already_checked_in"))
    }

    /** P216 (S9): the app paused by the server: kept, and the pass stops (one request per pass, not one per item). */
    @Test
    fun aPausedAppKeepsItAndStopsTheRun() {
        assertEquals(Settled.Keep(stop = true), Outbox.settle(item(), result(Outcome.SERVER_FAILED, SignIn.PAUSED).copy(paused = true), SignIn.CLIENT_REVOKED))
        assertEquals("any other server failure: kept, the pass goes on", Settled.Keep(stop = false), Outbox.settle(item(), result(Outcome.SERVER_FAILED), null))
    }

    @Test
    fun ob11_a429KeepsItAndStopsTheRun() {
        for (code in listOf(null, "limit_reached")) {
            assertEquals(Settled.Keep(stop = true), Outbox.settle(item(), result(Outcome.REFUSED, SlowDown.SLOW_DOWN).copy(slowDown = true), code))
        }
    }

    @Test
    fun ob5_noConnectionOrSignedOutKeepsItAndStops() {
        assertEquals(Settled.Keep(stop = true), Outbox.settle(item(), result(Outcome.NO_CONNECTION), null))
        assertEquals(Settled.Keep(stop = true), Outbox.settle(item(), result(Outcome.NOT_SIGNED_IN), null))
    }

    @Test
    fun ob6_decisionsAndAnythingUnknownNeedAConnection() {
        for (decision in listOf(Approvals.REVIEW, Approvals.VERIFY, Approvals.HR_CONFIRM, OtherApprovals.DECIDE, Presence.DECIDE, FaceRegistration.DECIDE, FaceQueue.RESOLVE, FaceQueue.REJECT, Sessions.END, SignupChecks.APPROVE, "anything.else")) {
            assertEquals(decision, SendClass.NEVER, Outbox.classOf(decision))
            assertFalse(decision, Outbox.keeps(decision))
        }
        for (step in listOf("confirm", "reopen", "cancel", "assign", "move_due")) assertFalse(step, Outbox.keeps(Tasks.ACT, step))
        assertEquals("Needs a connection.", Outbox.NEEDS_CONNECTION)
    }

    @Test
    fun ob7_theWaitingCheckInsHeaderIsOnlyPlainText() {
        assertEquals("eyJ1Ijoi.MEUCIQ", Outbox.pendingHeader("eyJ1Ijoi", "MEUCIQ"))
        assertNull("a line break never goes into a header", Outbox.pendingHeader("eyJ1\r\nX: y", "MEUCIQ"))
        assertNull(Outbox.pendingHeader("eyJ1", null))
        assertNull(Outbox.pendingHeader("", "MEUCIQ"))
        assertNull("too long for a header", Outbox.pendingHeader("a".repeat(8_000), "b"))
    }

    @Test
    fun l1_aLateSaveCarriesWhenItWasMadeAndTheClockOffset() {
        val india = java.time.ZoneOffset.ofHoursMinutes(5, 30)
        assertEquals(mapOf("made_at" to "2027-01-15T13:30:00+05:30", "clock_offset_s" to "-3"), Outbox.lateFields(t0 + 400, india, -3))
        assertEquals("2027-01-15T08:00:00Z", Outbox.lateFields(t0, java.time.ZoneOffset.UTC, 0)["made_at"])
        val task = item(method = Tasks.ACT, limit = 7 * Outbox.ONE_DAY_MS)
        assertFalse(Outbox.tooOld(task, t0 + 7 * Outbox.ONE_DAY_MS - 1, 90))
        assertTrue("late_save_max_days", Outbox.tooOld(task, t0 + 7 * Outbox.ONE_DAY_MS, 90))
        assertEquals("Check in at Site A: saved on this phone too long ago, so it was not sent. Do it again.", Outbox.tooOldWords(task))
    }

    @Test
    fun l2_aLateSavesRefusalsEachHaveTheirSentence() {
        assertEquals("It waited on this phone longer than the company system takes late saves, so it was not done. Do it again.", Outbox.lateRefusal("too_old_to_save"))
        assertEquals("The company system could not read when it was made, so it was not done. Do it again.", Outbox.lateRefusal("time_invalid"))
        for (clock in listOf("time_future", "clock_invalid")) assertEquals("The phone's clock is wrong, so it was not done. Set the phone to automatic time and do it again.", Outbox.lateRefusal(clock))
        assertEquals("A decision is made only with a connection, so it was not done. Do it again with signal.", Outbox.lateRefusal("online_only"))
        assertNull(Outbox.lateRefusal("changed"))
        for (code in listOf("too_old_to_save", "time_invalid", "time_future", "clock_invalid", "online_only")) {
            assertEquals(code, Outbox.lateRefusal(code), Outbox.refusalWords(Tasks.ACT, code, "x"))
            assertEquals(code, Outbox.lateRefusal(code), Outbox.refusalWords(Tasks.ADD, code, "x"))
        }
        val refused = Outbox.settle(item(method = Tasks.ADD), result(Outcome.REFUSED), "too_old_to_save") as Settled.Done
        assertEquals("Not accepted: Check in at Site A. " + Outbox.lateRefusal("too_old_to_save"), refused.told.sentence)
    }

    @Test
    fun c_queue_ownWorkThatTheServerTakesLate() {
        val queue = Outbox.ROUTES.filter { it.sendClass == SendClass.QUEUE }.map { it.row }
        assertEquals((1..12).map { "C$it" } + listOf("C51", "C52", "C58"), queue)
        assertEquals(listOf("C1", "C2", "C4", "C5", "C6", "C7", "C10", "C12", "C51", "C52", "C58"), Outbox.ROUTES.filter { it.wired }.map { it.row })
        // A3, TR7: a team request without an answer is kept and sent by itself.
        assertTrue(Outbox.keeps(TeamRequests.REQUEST))
        // b90: My team's online mark, kept after a lost answer or a pause.
        assertTrue(Outbox.keeps(Attendance.SAVE_CAPTURE))
        assertTrue(Outbox.keeps(Attendance.CHECK_IN))
        assertTrue(Outbox.keeps(Attendance.CHECK_OUT))
        // L1 (OUT-1, owner 6 Dec; contract cc5065183fe5): the person's own task writes are late saves.
        assertTrue(Outbox.keeps(Tasks.ADD))
        for (step in listOf("start", "wait", "done")) assertTrue(step, Outbox.keeps(Tasks.ACT, step))
        assertEquals("a late save, but no screen calls it", SendClass.QUEUE, Outbox.classOf("erpnext_drive_integrations.custom_hr.api.self_correct"))
        // Kept elsewhere or by the next piece, not in this outbox today.
        for (later in listOf(Attendance.SUBMIT, SignIn.REGISTER_PHONE, CrashReport.METHOD)) {
            assertEquals(later, SendClass.QUEUE, Outbox.classOf(later))
            assertFalse(later, Outbox.keeps(later))
        }
    }

    @Test
    fun c_never_everyDecisionSignUpRegistrationAndMoney() {
        val never = Outbox.ROUTES.filter { it.sendClass == SendClass.NEVER }
        assertEquals((13..50).map { "C$it" } + "C56" + "C57" + "C70" + "C66" + "C67" + "C68" + (59..65).map { "C$it" } + "C69" + "C71" + "C72" + "C73" + "C74" + "C75" + "C76" + "C77" + "C78" + "C79", never.map { it.row })
        assertTrue(never.none { it.wired })
        assertEquals("the row names the call the app makes", "C49", never.single { it.method == Heartbeat.CALL }.row)
    }

    @Test
    fun c_ask_notKeptUntilTheMdSays() {
        val ask = Outbox.ROUTES.filter { it.sendClass == SendClass.ASK }
        assertEquals(listOf("C53", "C54", "C55"), ask.map { it.row })
        // P237 (13 Dec): the person's own leave request and its cancel are late saves with a request ID.
        assertTrue(Outbox.keeps(MyHr.APPLY))
        assertTrue(Outbox.keeps(MyHr.CANCEL))
        assertEquals("a manager's done on someone else's task", SendClass.ASK, Outbox.classOf(Tasks.ACT, "done", ownTask = false))
        assertFalse(Outbox.keeps(Tasks.ACT, "done", ownTask = false))
        for (step in listOf("start", "wait")) assertFalse("OB6: another person's task", Outbox.keeps(Tasks.ACT, step, ownTask = false))
    }

    @Test
    fun c_everySaveOnceInTheTable() {
        val pairs = Outbox.ROUTES.map { it.method to it.action }
        assertEquals(pairs.size, pairs.toSet().size)
        assertEquals(Outbox.ROUTES.size, Outbox.ROUTES.map { it.row }.toSet().size)
    }
}
