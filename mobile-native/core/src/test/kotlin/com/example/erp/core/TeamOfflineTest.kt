package com.example.erp.core

import java.time.LocalDate
import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The core rows of the path table in TeamOffline.kt (X rows); the app's rows are in TeamMarksTest, PhoneFacesTest and
 * AttendanceScreensTest. Faces are plain 512-number readings along chosen directions, never real faces.
 */
class TeamOfflineTest {
    private val limits = FaceLimits(
        matchLine = 0.45, matchMargin = 0.05, resemblesFloor = 0.3, liveOk = 0.8, liveFloor = 0.3, reregistrationAttempts = 3,
        reregistrationDays = 7, reregistrationMinHours = 1, attemptWindowMinutes = 10, picksBeforeBlock = 5, failedChecksMarkByHand = 5,
        handMarksBeforeReregistration = 3, daysWithoutSyncStop = 2, daysWithoutContactWipe = 7, capturePerHour = 120, identifyPerHour = 120,
    )

    /** A reading made of the given directions with their weights. */
    private fun face(vararg parts: Pair<Int, Double>) = FloatArray(512).also { v -> for ((i, w) in parts) v[i] = w.toFloat() }

    private val stranger = face(9 to 1.0)
    private val held = HeldMatch(mapOf("EMP-1" to listOf(face(1 to 1.0)), "EMP-2" to listOf(face(2 to 1.0))), listOf(stranger), limits, "model-1")

    private val id1 = "capture-0000000000000001"
    private val req1 = "request-0000000000000001"
    private val fix = PlaceRead.Fix(17.385, 78.4867, 12.0, LocalDateTime.of(2026, 12, 6, 9, 0, 0))
    private val phoneNow = LocalDateTime.of(2026, 12, 6, 9, 0, 5)
    private val serverNow = LocalDateTime.of(2026, 12, 6, 9, 1, 5)

    private fun frozen(mark: FaceMark = FaceMark(FaceMark.MATCHED, score = 0.9), times: Map<String, LocalDateTime> = emptyMap(), place: PlaceRead.Fix = fix) =
        TeamOffline.freeze(id1, req1, "sup@example.com", "EMP-1", "Worker One", "SITE-A", "SHIFT-DAY", "data:image/jpeg;base64,AAAA", place, phoneNow, serverNow, 1_000L, mark, times, "model-1")

    private fun answer(id: String? = id1, result: String? = "created", state: String? = null, reason: String? = null, code: String? = null, message: String? = null) =
        CaptureAnswer(id, "FC-1", result, state, null, reason, code, message)

    private fun row(id: String, state: MarkState, at: Long = 1_000L) =
        MarkRow(id, "sup@example.com", "EMP-1", "Worker One", "SITE-A", "SHIFT-DAY", LocalDate.of(2026, 12, 6), at, state, "words")

    @Test
    fun x2_nobodyRecognised_isAFailedCheck_withTheBestWorkerAndScore() {
        assertEquals("a clear face is recognised", PhoneMatch("EMP-1", 1.0, true), held.match(face(1 to 1.0), live = true))
        val none = held.match(face(3 to 1.0), live = true)
        assertFalse(none.recognised)
        assertEquals(0.0, none.score!!, 1e-9)
        assertEquals("a reading that is no face", PhoneMatch(null, null, false), held.match(FloatArray(512), live = true))
    }

    @Test
    fun x3_aHandMark_carriesItsSessionAndItsFailedChecks() {
        val a1 = "attempt-0000000000000001"
        val a2 = "attempt-0000000000000002"
        val hand = FaceMark(FaceMark.BY_HAND, sessionAttempts = listOf(a1, a2), score = 0.2)
        val times = mapOf(a1 to LocalDateTime.of(2026, 12, 6, 8, 58), a2 to LocalDateTime.of(2026, 12, 6, 8, 59))
        val m = frozen(hand, times)!!
        assertTrue(m.handMark)
        assertTrue(m.captures, m.captures.contains("\"session_attempts\":[\"$a1\",\"$a2\"]"))
        assertTrue(m.captures, m.captures.contains("\"phone\":{\"by_hand\":\"EMP-1\",\"score\":0.2,\"model_id\":\"model-1\"}"))
        assertTrue(m.attempts, m.attempts.contains("{\"attempt_id\":\"$a1\",\"employee\":\"EMP-1\",\"device_at\":\"2026-12-06 08:58:00\",\"clock_offset_s\":60,\"site\":\"SITE-A\"}"))
        assertNull("a hand mark without the time of a failed check", frozen(hand, times - a2))
        assertNull("a hand mark without its session", frozen(FaceMark(FaceMark.PICKED, score = 0.4), emptyMap()))
        // The pick (I5-I8 on the phone): blocked, another worker recognised, too unlike, accepted.
        assertEquals(Identified.Pick(accepted = false, otherWorker = true), held.pick(face(2 to 1.0), "EMP-1"))
        assertEquals(Identified.Pick(accepted = false, otherWorker = false), held.pick(face(3 to 1.0), "EMP-1"))
        assertEquals(Identified.Pick(accepted = true, otherWorker = false), held.pick(face(1 to 0.4, 3 to 0.9), "EMP-1"))
        val blocked = Standing("EMP-1", 0, 3, false, null, null, null, null, 5, 5, true, 0, 5, false, 0, 3, false, false)
        val withBlock = HeldMatch(mapOf("EMP-1" to listOf(face(1 to 1.0))), listOf(stranger), limits, "model-1", mapOf("EMP-1" to blocked))
        assertEquals(Identified.Refused("pick_blocked", ""), withBlock.pick(face(1 to 1.0), "EMP-1"))
    }

    @Test
    fun x4_tooClose_underTheLine_orAStrangerOnTop_isNotRecognised_byTheServersNumbers() {
        val close = HeldMatch(mapOf("EMP-1" to listOf(face(1 to 1.0)), "EMP-2" to listOf(face(1 to 1.0, 2 to 0.1))), listOf(stranger), limits, "model-1")
        assertFalse("within the margin of the next worker", close.match(face(1 to 1.0), live = true).recognised)
        assertFalse("under the match line", held.match(face(1 to 0.4, 3 to 0.92), live = true).recognised)
        assertFalse("a stranger on top", held.match(face(1 to 0.6, 9 to 0.8), live = true).recognised)
        val alone = HeldMatch(mapOf("EMP-1" to listOf(face(1 to 1.0)), "EMP-2" to listOf(face(2 to 1.0))), listOf(stranger), limits, "model-1")
        assertFalse("a stranger below the top but within the margin, the next worker far away", alone.match(face(1 to 0.72, 9 to 0.69), live = true).recognised)
        assertFalse("no strangers: the margin cannot be measured", HeldMatch(mapOf("EMP-1" to listOf(face(1 to 1.0))), emptyList(), limits, "m").match(face(1 to 1.0), true).recognised)
        // P310: the server's line, never looser than before (core FaceNumbers): a lower line does not take the same face.
        val low = HeldMatch(mapOf("EMP-1" to listOf(face(1 to 1.0))), listOf(stranger), limits.copy(matchLine = 0.35), "m")
        assertFalse(low.match(face(1 to 0.4, 3 to 0.92), live = true).recognised)
        // The best of a worker's templates counts.
        val two = HeldMatch(mapOf("EMP-1" to listOf(face(4 to 1.0), face(1 to 1.0))), listOf(stranger), limits, "m")
        assertTrue(two.match(face(1 to 1.0), live = true).recognised)
    }

    @Test
    fun x5_notALiveFace_isNotRecognised() {
        assertFalse(held.match(face(1 to 1.0), live = false).recognised)
    }

    @Test
    fun x9_aMadeUpPlace_isKeptAndSaysSo_andTheTimesAreOnThePhonesClock() {
        val m = frozen(place = fix.copy(mock = true))!!
        assertTrue(m.captures, m.captures.contains("\"mock_location\":true"))
        assertTrue(m.captures, m.captures.contains("\"gps_captured_at\":\"2026-12-06 09:00:00\""))
        assertTrue(m.captures, m.captures.contains("\"device_captured_at\":\"2026-12-06 09:00:05\",\"clock_offset_s\":60"))
        assertTrue(m.captures, m.captures.contains("\"offline\":true"))
        assertEquals("[]", m.attempts)
        assertEquals("the server's day", LocalDate.of(2026, 12, 6), m.day)
        assertNull("a score that is no number", frozen(FaceMark(FaceMark.MATCHED, score = Double.NaN)))
        // The five points the photo was lined up on and the live reading go with it (API.md `points`, `phone.live`).
        val five = listOf(10.0 to 20.0, 30.0 to 20.0, 20.0 to 30.0, 12.0 to 40.0, 28.0 to 40.0)
        val withPoints = frozen(FaceMark(FaceMark.MATCHED, score = 0.9, live = 0.93, points = five))!!
        assertTrue(withPoints.captures, withPoints.captures.contains("\"points\":[[10.0,20.0],[30.0,20.0],[20.0,30.0],[12.0,40.0],[28.0,40.0]]"))
        assertTrue(withPoints.captures, withPoints.captures.contains("\"phone\":{\"recognised\":\"EMP-1\",\"score\":0.9,\"live\":0.93,\"model_id\":\"model-1\"}"))
        assertFalse("not five points: none sent", frozen(FaceMark(FaceMark.MATCHED, score = 0.9, points = five.take(4)))!!.captures.contains("points"))
        assertNull("a live reading out of range", frozen(FaceMark(FaceMark.MATCHED, score = 0.9, live = 1.5)))
        assertNull("TM-S7: a photo above 4,000,000 characters", TeamOffline.freeze(id1, req1, "u", "EMP-1", "W", "S", "D", "a".repeat(TeamOffline.MOST_PHOTO + 1), fix, phoneNow, serverNow, 1L, FaceMark(FaceMark.MATCHED, score = 0.9), emptyMap(), "m"))
    }

    @Test
    fun x10_theSameWorkerSiteShiftAndDay_waitingOrChecking_isNotKeptTwice() {
        val m = frozen()!!
        assertEquals(m.key, TeamOffline.open(listOf(row(id1, MarkState.CHECKING)), m.key)?.key)
        assertNull("a told one does not hold the worker", TeamOffline.open(listOf(row(id1, MarkState.RECORDED)), m.key))
        assertNull("another shift", TeamOffline.open(listOf(row(id1, MarkState.WAITING).copy(shift = "SHIFT-NIGHT")), m.key))
    }

    @Test
    fun x12_checking_theWaitingMarkGoes_andItsRowSaysChecking() {
        val a = TeamOffline.apply(listOf(frozen()!!), emptyList(), listOf(answer(state = "Checking")), 2_000L) { error("no new ID") }
        assertTrue(a.waiting.isEmpty())
        assertEquals(MarkState.CHECKING, a.rows.single().state)
        assertEquals(TeamOffline.CHECKING, a.rows.single().words)
    }

    @Test
    fun x13_matched_isRecordedInTheSupervisorsName() {
        val a = TeamOffline.apply(emptyList(), listOf(row(id1, MarkState.CHECKING)), listOf(answer(state = "Matched")), 2_000L) { "" }
        assertEquals(MarkState.RECORDED, a.rows.single().state)
        assertEquals("Recorded for Worker One.", a.rows.single().words)
    }

    @Test
    fun x14_needsReview_withItsReason_orNotRecordedWhenTheServerCouldNotCheck() {
        assertEquals(Settle.Told(MarkState.WITH_PM, "Worker One: waiting for the project manager: it was marked by hand."), TeamOffline.settle(answer(state = "Needs review", reason = "marked_by_hand"), "Worker One"))
        assertEquals(Settle.Told(MarkState.WITH_PM, "Worker One: waiting for the project manager."), TeamOffline.settle(answer(state = "Needs review", reason = "new_reason"), "Worker One"))
        assertEquals(MarkState.NOT_RECORDED, (TeamOffline.settle(answer(state = "Needs review", reason = "server_check_failed"), "Worker One") as Settle.Told).state)
    }

    @Test
    fun x15_anotherSupervisorFirst_isNotRecorded_andSaysWhy() {
        assertEquals(Settle.Told(MarkState.NOT_RECORDED, "Not recorded for Worker One: already recorded by another supervisor."), TeamOffline.settle(answer(result = "refused", code = "already_marked"), "Worker One"))
        assertEquals(MarkState.WITH_PM, (TeamOffline.settle(answer(state = "Needs review", reason = "not_recorded"), "Worker One") as Settle.Told).state)
    }

    @Test
    fun x16_aCaptureRefusedAlone_isToldAndCleared_neverResent() {
        val a = TeamOffline.apply(listOf(frozen()!!), emptyList(), listOf(answer(result = "refused", code = "phone_sync_too_old")), 2_000L) { error("no new ID") }
        assertTrue(a.waiting.isEmpty())
        assertEquals("Not recorded for Worker One: this phone had not been online for too long when it was taken.", a.rows.single().words)
        assertEquals("an unknown code: the server's own sentence", "Not recorded for Worker One: Ask HR.", TeamOffline.refusedWords("new_code", "Worker One", "Ask HR."))
        assertEquals("Not recorded for Worker One: it was not accepted.", TeamOffline.refusedWords("new_code", "Worker One", null))
        assertEquals(WholeSync.DROP, TeamOffline.whole(403, "not_your_worker"))
    }

    @Test
    fun x17_olderThanTheAgeLimit_isNotSent_oneSettingFromTheServer() {
        assertEquals("TM-S1 default: days_without_sync_stop + 1", 3, TeamOffline.ageLimitDays(limits))
        assertFalse(TeamOffline.tooOld(0L, 3 * TeamOffline.DAY - 1, limits))
        assertTrue(TeamOffline.tooOld(0L, 3 * TeamOffline.DAY, limits))
        assertTrue(TeamOffline.tooOld(0L, 2 * TeamOffline.DAY, limits.copy(daysWithoutSyncStop = 1)))
        // In the outbox (C12): its limit is this setting, and it says who records the day instead.
        val item = Pending(req1, TeamOffline.SYNC, mapOf("capture_id" to id1), TeamOffline.what("Worker One"), "d", "d", "u", 0L, limitMs = 3 * TeamOffline.DAY)
        assertTrue(Outbox.keeps(TeamOffline.SYNC))
        assertTrue(Outbox.tooOld(item, 3 * TeamOffline.DAY, Requests.KEEP_DAYS))
        assertEquals("Mark Worker One present, without signal: saved on this phone too long ago, so it was not sent. Ask your project manager to record the day.", Outbox.tooOldWords(item))
    }

    @Test
    fun x18_aResend_isTheSameRequestIdAndTheSameBytes() {
        val m = frozen()!!
        val stored = mapOf(
            "capture_id" to m.captureId, "request_id" to m.requestId, "user" to m.user, "employee" to m.employee, "name" to m.name, "site" to m.site,
            "shift" to m.shift, "day" to m.day.toString(), "taken_at_ms" to m.takenAtMs, "hand_mark" to m.handMark, "captures" to m.captures, "attempts" to m.attempts,
        )
        assertEquals(TeamOffline.syncArgs("dev-1", m), TeamOffline.syncArgs("dev-1", TeamOffline.mark(stored)!!))
        assertEquals("false", TeamOffline.syncArgs("dev-1", m)["complete"])
        assertEquals("a repeated answer is read as its state", Settle.Checking, TeamOffline.settle(answer(result = "repeated", state = "Checking"), "Worker One"))
        assertNull("a repeated flag that is no yes or no", TeamOffline.capture(mapOf("capture_id" to id1, "repeated" to "yes")))
        val again = TeamOffline.capture(mapOf("capture_id" to id1, "name" to "FC-1", "result" to "created", "state" to "Checking", "repeated" to true))!!
        assertEquals("the first answer, repeated: read as its state", Settle.Checking, TeamOffline.settle(again, "Worker One"))
    }

    @Test
    fun x19_anAnswerForSomeMarksOnly_settlesEachByItsOwnId() {
        val other = frozen()!!.copy(captureId = "capture-0000000000000002")
        val a = TeamOffline.apply(listOf(frozen()!!, other), listOf(row("capture-0000000000000003", MarkState.CHECKING)), listOf(answer(state = "Checking")), 2_000L) { "" }
        assertEquals(listOf(other), a.waiting)
        assertEquals(listOf(MarkState.CHECKING, MarkState.CHECKING), a.rows.map { it.state })
        assertEquals("a told row goes after a week (it carries a name)", 0,
            TeamOffline.apply(emptyList(), listOf(row(id1, MarkState.RECORDED, 0L)), emptyList(), TeamOffline.TOLD_DAYS * TeamOffline.DAY) { "" }.rows.size)
        assertEquals("one still checking stays", 1,
            TeamOffline.apply(emptyList(), listOf(row(id1, MarkState.CHECKING, 0L)), emptyList(), TeamOffline.TOLD_DAYS * TeamOffline.DAY) { "" }.rows.size)

        assertEquals("without a true time nothing goes", 1,
            TeamOffline.apply(emptyList(), listOf(row(id1, MarkState.RECORDED, 0L)), emptyList(), null) { "" }.rows.size)
    }

    @Test
    fun x17_tooOld_byTheItemsLimit_neverPastTheServersKeepDays() {
        val day = TeamOffline.DAY
        assertFalse(TeamOffline.tooOld(0L, 3 * day - 1, 3 * day))
        assertTrue(TeamOffline.tooOld(0L, 3 * day, 3 * day))
        assertFalse(TeamOffline.tooOld(0L, 89 * day, null))
        assertTrue(TeamOffline.tooOld(0L, Requests.KEEP_DAYS * day, null))
    }

    @Test
    fun x20_limitReachedInsideTheAnswer_isKept_withANewRequestId() {
        val a = TeamOffline.apply(listOf(frozen()!!), emptyList(), listOf(answer(result = "refused", code = "limit_reached")), 2_000L) { "request-0000000000000009" }
        val again = a.waiting.single()
        assertEquals("request-0000000000000009", again.requestId)
        assertEquals(frozen()!!.captures, again.captures)
        assertTrue(a.rows.isEmpty())
    }

    @Test
    fun x21_inProgress_aServerFailure_or401_keepTheMark() {
        assertEquals(WholeSync.KEEP, TeamOffline.whole(409, "in_progress"))
        assertEquals(WholeSync.KEEP, TeamOffline.whole(503, null))
        assertEquals(WholeSync.STOP, TeamOffline.whole(401, null))
        // P216 (S9): the app paused by the server: kept, nothing more this pass.
        assertEquals(WholeSync.STOP, TeamOffline.whole(503, SignIn.CLIENT_REVOKED))
        assertEquals(WholeSync.NEW_ID, TeamOffline.whole(409, "request_id_used"))
        assertEquals(WholeSync.WIPE, TeamOffline.whole(403, "phone_revoked"))
        assertEquals("a gateway's 403 without a code keeps the mark", WholeSync.KEEP, TeamOffline.whole(403, null))
        assertEquals(WholeSync.KEEP, TeamOffline.whole(413, null))
        assertEquals("a code this app does not know keeps it", WholeSync.KEEP, TeamOffline.whole(400, "new_code"))
        assertEquals(WholeSync.DROP, TeamOffline.whole(400, "capture_invalid"))
    }

    @Test
    fun x32_marksFinal_isNeverTriedAgain() {
        assertEquals(WholeSync.FINAL, TeamOffline.whole(403, "phone_not_attested", marksFinal = true))
        assertEquals("without the field it may still pass later", WholeSync.KEEP, TeamOffline.whole(403, "phone_not_attested"))
        assertEquals("the wipe codes stay a wipe", WholeSync.WIPE, TeamOffline.whole(403, "phone_revoked", marksFinal = true))
        assertEquals("the field without a code is not read", WholeSync.KEEP, TeamOffline.whole(403, null, marksFinal = true))
        assertEquals("only beside phone_not_attested", WholeSync.KEEP, TeamOffline.whole(403, "phone_key_unsupported", marksFinal = true))
        assertEquals(WholeSync.NEW_ID, TeamOffline.whole(409, "request_id_used", marksFinal = true))
        assertEquals(WholeSync.DROP, TeamOffline.whole(400, "capture_invalid", marksFinal = true))
        assertEquals(WholeSync.STOP, TeamOffline.whole(401, "x", marksFinal = true))
        assertEquals("Worker A: this mark can't be sent. Mark the worker again.", TeamOffline.finalWords("Worker A"))
    }

    @Test
    fun myTeam_countsWhatIsSavedOnThisPhone() {
        // X22 itself: the outbox lists each waiting mark at sign-out by its line (PhoneFacesTest x22).
        assertEquals("Mark Worker One present, without signal", TeamOffline.what("Worker One"))
        assertEquals("Saved on this phone: 1 waiting to send, 1 checking.", TeamOffline.countWords(listOf(row(id1, MarkState.WAITING), row("x", MarkState.CHECKING), row("y", MarkState.RECORDED))))
    }

    @Test
    fun x24_beforeAWipe_theMarksGoUpOnlyWhenThePhoneWasNotRemoved() {
        assertTrue(TeamOffline.uploadBeforeWipe(null))
        assertTrue(TeamOffline.uploadBeforeWipe("face_part_not_granted"))
        assertFalse(TeamOffline.uploadBeforeWipe("phone_revoked"))
    }

    @Test
    fun x28_unknown_saysMarkAgain() {
        val a = TeamOffline.apply(emptyList(), listOf(row(id1, MarkState.CHECKING)), listOf(answer(result = null, state = "unknown")), 2_000L) { "" }
        assertEquals(MarkState.NOT_RECORDED, a.rows.single().state)
        assertEquals("Worker One: " + TeamOffline.UNKNOWN, a.rows.single().words)
        assertEquals("a state this app does not know stays checking", Settle.Checking, TeamOffline.settle(answer(state = "Later"), "Worker One"))
    }

    @Test
    fun x29_nothingWaits_oneEmptyCompleteSync() {
        assertEquals(
            mapOf("device_id" to "dev-1", "request_id" to req1, "complete" to "true", "captures" to "[]", "attempts" to "[]"),
            TeamOffline.emptySync("dev-1", req1),
        )
    }

    @Test
    fun x31_aDamagedStoredMarkOrList_isUnreadable_neverEmpty() {
        val m = frozen()!!
        val good = mapOf(
            "capture_id" to m.captureId, "request_id" to m.requestId, "user" to m.user, "employee" to m.employee, "name" to m.name, "site" to m.site,
            "shift" to m.shift, "day" to "2026-12-06", "taken_at_ms" to 1000L, "hand_mark" to false, "captures" to m.captures, "attempts" to m.attempts,
        )
        assertEquals(m, TeamOffline.mark(good))
        assertNull(TeamOffline.mark(good - "captures"))
        assertNull(TeamOffline.mark(good + ("captures" to "{}")))
        assertNull(TeamOffline.mark(good + ("request_id" to "short")))
        assertNull(TeamOffline.mark(good + ("hand_mark" to "false")))
        assertEquals("P370: only the bad row is left out", emptyList<MarkRow>(), TeamOffline.rows(listOf(mapOf("capture_id" to id1))))
        assertNull(TeamOffline.rows("not a list"))
        assertEquals(emptyList<MarkRow>(), TeamOffline.rows(emptyList<Any>()))
        assertNotEquals(null, TeamOffline.rows(listOf(row(id1, MarkState.WITH_PM)).map {
            mapOf("capture_id" to it.captureId, "user" to it.user, "employee" to it.employee, "name" to it.name, "site" to it.site, "shift" to it.shift,
                "day" to it.day.toString(), "taken_at_ms" to it.takenAtMs, "state" to it.state.name, "words" to it.words)
        }))
        assertNull("a damaged answer is unreadable", TeamOffline.states(mapOf("captures" to "X"), { listOf(mapOf("capture_id" to 5)) }))
        assertNull("no captures at all", TeamOffline.states(emptyMap()) { null })
    }
}
