package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in FacePicks.kt (K, M and T rows). */
class FacePicksTest {
    private val floor = 0.30
    private val limit = AppSettings.PICKS_BEFORE_BLOCK.default
    private val after = AppSettings.FAILED_CHECKS_MARK_BY_HAND.default
    private val day = 86_400_000L
    private val now = 100 * day

    /** A team capture of "Worker A"; by default the session already has its failed checks, so hand marking is open. */
    private fun pick(score: Double?, recognised: String? = null, picks: Int = 0, live: Boolean = true, failed: Int = after) =
        FacePicks.decide(live, recognised, "Worker A", own = false, score = score, picks = picks, limit = limit, floor = floor, failedChecks = failed, after = after)

    /** One's own check-in as "Worker A". */
    private fun own(score: Double?, recognised: String? = null, live: Boolean = true) =
        FacePicks.decide(live, recognised, "Worker A", own = true, score = score, picks = 99, limit = limit, floor = floor, failedChecks = 0, after = after)

    private fun check(d: FaceDecision, outcome: FaceOutcome, pick: Boolean, failed: Boolean) {
        assertEquals(d.words, outcome, d.outcome)
        assertEquals("pick: ${d.words}", pick, d.pick)
        assertEquals("failed attempt: ${d.words}", failed, d.failedAttempt)
        assertFalse("names nobody: ${d.words}", "Worker" in d.words)
    }

    @Test
    fun k01RecognisedAndAccepted() {
        check(pick(0.80, recognised = "Worker A"), FaceOutcome.ACCEPTED, pick = false, failed = false)
        // One spelling: spaces and capitals do not make another person.
        check(pick(0.80, recognised = " worker  a "), FaceOutcome.ACCEPTED, pick = false, failed = false)
        // Also before any failed check: a recognition needs no session.
        check(pick(0.80, recognised = "Worker A", failed = 0), FaceOutcome.ACCEPTED, pick = false, failed = false)
        // A recognition ends only the session's run of failed checks (the owner, #225, 11:36): the person stays the same.
        val session = Capture("Worker A", listOf("a1", "a2"))
        assertEquals(Capture("Worker A"), session.recognised())
    }

    @Test
    fun k02PickedAboveTheLine() {
        val d = pick(0.50)
        check(d, FaceOutcome.HAND_MARK, pick = true, failed = true)
        // A pick is a hand mark: it waits for the project manager.
        assertTrue(d.handMark)
        assertTrue(d.words, d.words.startsWith("Marked by hand: waiting for the project manager."))
    }

    @Test
    fun k03PickedFromTheFloorToTheLine() {
        check(pick(0.30), FaceOutcome.HAND_MARK, pick = true, failed = true)
        check(pick(0.4499), FaceOutcome.HAND_MARK, pick = true, failed = true)
    }

    @Test
    fun k04PickedBelowTheFloor() {
        check(pick(0.2999), FaceOutcome.TO_PM, pick = true, failed = false)
        check(pick(-0.1), FaceOutcome.TO_PM, pick = true, failed = false)
        // A broken score is never taken as a resemblance.
        check(pick(Double.NaN), FaceOutcome.TO_PM, pick = true, failed = false)
    }

    @Test
    fun k05RecognisedAsAnotherWorker() {
        // check() also proves the sentence names nobody: the other worker's name is never shown.
        check(pick(0.90, recognised = "Worker B"), FaceOutcome.TO_PM_AND_HR, pick = true, failed = false)
        // Even at the pick limit, the other face goes to HR, not only to hand marking.
        check(pick(0.90, recognised = "Worker B", picks = limit), FaceOutcome.TO_PM_AND_HR, pick = true, failed = false)
        // Before the session is open no pick was possible, so it is none; nor a failed check of this person.
        val early = pick(0.90, recognised = "Worker B", failed = 1)
        check(early, FaceOutcome.TO_PM_AND_HR, pick = false, failed = false)
        assertFalse(early.failedCheck)
    }

    @Test
    fun k06NotSureThenPicked() {
        // "Not sure: Worker A or Worker B" is not recognised: the score against A decides, as K2 to K4.
        check(pick(0.47, recognised = null), FaceOutcome.HAND_MARK, pick = true, failed = true)
        check(pick(0.10, recognised = null), FaceOutcome.TO_PM, pick = true, failed = false)
    }

    @Test
    fun k07PickLimitReached() {
        val blocked = pick(0.80, picks = limit)
        check(blocked, FaceOutcome.BLOCKED_BY_HAND, pick = false, failed = false)
        assertTrue("still a hand mark for the PM", blocked.handMark)
        check(pick(0.80, picks = limit + 3), FaceOutcome.BLOCKED_BY_HAND, pick = false, failed = false)
        check(pick(0.80, picks = limit - 1), FaceOutcome.HAND_MARK, pick = true, failed = true)
        // Second review, 1 Dec: at the limit a face below the floor is still refused, never let through by hand.
        check(pick(0.10, picks = limit), FaceOutcome.TO_PM, pick = true, failed = false)
        check(pick(Double.NaN, picks = limit), FaceOutcome.TO_PM, pick = true, failed = false)
        assertEquals(5, limit)
    }

    @Test
    fun k08NotRegisteredOrMixed() {
        // Never marked, by face or by hand (P155): also with every failed check of the session behind it.
        val d = pick(null)
        check(d, FaceOutcome.NOT_REGISTERED, pick = false, failed = false)
        assertFalse(d.failedCheck)
        assertEquals("Face not registered yet: cannot be marked present. HR registers it.", d.words)
        assertEquals(d.words, FacePicks.notMarkable(WorkerFace.NOT_REGISTERED))
        check(pick(null, failed = 0), FaceOutcome.NOT_REGISTERED, pick = false, failed = false)
    }

    @Test
    fun k09NotLive() {
        check(pick(0.90, live = false), FaceOutcome.TAKE_AGAIN, pick = false, failed = false)
        check(pick(0.90, recognised = "Worker A", live = false), FaceOutcome.TAKE_AGAIN, pick = false, failed = false)
        check(pick(null, recognised = "Worker B", picks = limit, live = false), FaceOutcome.TAKE_AGAIN, pick = false, failed = false)
        assertFalse("not a failed check", pick(0.90, live = false, failed = 1).failedCheck)
    }

    @Test
    fun k10ReregistrationStartsAtZero() {
        val picks = listOf(now - 9 * day, now - 8 * day, now - 7 * day, now - 6 * day, now - 5 * day)
        assertEquals(5, FacePicks.picksSince(picks, registeredAt = 0, now = now))
        assertEquals(0, FacePicks.picksSince(picks, registeredAt = now - day, now = now))
        assertEquals(2, FacePicks.picksSince(picks, registeredAt = now - 6 * day, now = now))
        // A clock set back never makes picks disappear (second review, 1 Dec).
        assertEquals(3, FacePicks.picksSince(listOf(now + 1, now + day, now + 30 * day), registeredAt = 0, now = now))
        check(pick(0.80, picks = FacePicks.picksSince(picks, now - day, now)), FaceOutcome.HAND_MARK, pick = true, failed = true)
    }

    @Test
    fun k11TheReviewIsTheServers() {
        // P155: the supervisor review counts a week's marks on the server; the phone only knows the setting.
        assertEquals(10, AppSettings.HAND_MARK_REVIEW_PERCENT.default)
        assertEquals(5 to 15, AppSettings.HAND_MARK_REVIEW_PERCENT.min to AppSettings.HAND_MARK_REVIEW_PERCENT.max)
    }

    @Test
    fun k13HandMarkingOnlyAfterTheFailedChecksOfOneSession() {
        assertEquals(5, after)
        // The 1st to 4th failed check: take again; no pick, no hand mark.
        for (n in 1 until after) {
            val d = pick(0.50, failed = n)
            check(d, FaceOutcome.FAILED_CHECK, pick = false, failed = false)
            assertTrue(d.failedCheck)
            assertFalse(d.handMark)
            assertTrue(d.words, "($n so far)" in d.words)
        }
        // The 5th: the hand mark.
        assertTrue(pick(0.50, failed = after).handMark)
        // The session counts each attempt once by its ID, and a new person starts a new one.
        var session = Capture("Worker A")
        for (id in listOf("a1", "a2", "a2", "a3", "a4")) session = session.failed(id)
        assertEquals(listOf("a1", "a2", "a3", "a4"), session.failedAttempts)
        assertFalse(session.handMarkOpen(after))
        session = session.failed("a5")
        assertTrue(session.handMarkOpen(after))
        assertEquals(session, session.next("Worker A"))
        assertEquals(Capture("Worker B"), session.next("Worker B"))
        // The setting's range is 1 to 5.
        assertEquals(1 to 5, AppSettings.FAILED_CHECKS_MARK_BY_HAND.min to AppSettings.FAILED_CHECKS_MARK_BY_HAND.max)
    }

    @Test
    fun k14TheHourlyLimitOnlyWaits() {
        // Nothing but failed checks opens hand marking: a session with none stays closed whatever happened.
        assertFalse(Capture("Worker A").handMarkOpen(after))
        assertEquals(FaceOutcome.FAILED_CHECK, pick(0.50, failed = 0).outcome)
        assertEquals(After.BACK, Attendance.refusal("limit_reached", "x").after)
    }

    @Test
    fun k15HandMarksInARollingWeekOpenReregistration() {
        val limit = AppSettings.HAND_MARKS_BEFORE_REREGISTRATION.default
        assertEquals(3, limit)
        val two = listOf(now - 6 * day, now - day)
        assertFalse(FacePicks.reregistrationDue(two, now, limit))
        assertTrue(FacePicks.reregistrationDue(two + now, now, limit))
        // A rolling 7 days, not a calendar week: 7 days ago is out, a moment later is in.
        assertFalse(FacePicks.reregistrationDue(two + (now - 7 * day), now, limit))
        assertTrue(FacePicks.reregistrationDue(two + (now - 7 * day + 1), now, limit))
        // P310: the server's `face_count_window_days` (7 to 30) widens the window; 7 when not given.
        assertTrue(FacePicks.reregistrationDue(two + (now - 10 * day), now, limit, days = 14))
        assertFalse(FacePicks.reregistrationDue(two + (now - 10 * day), now, limit))
        // The clock set back: a hand mark dated after now still counts.
        assertTrue(FacePicks.reregistrationDue(two + (now + day), now, limit))
    }

    @Test
    fun k16AFirstRegistrationWaitingForThePmIsNotRegisteredYet() {
        assertEquals("Not approved yet: waiting for the project manager.", FacePicks.notMarkable(WorkerFace.WAITING_FOR_PM))
        assertEquals(null, FacePicks.notMarkable(WorkerFace.REGISTERED))
        // The server's `face_people` `face_state` (the owner, #225, 13:36): a waiting first registration is not registered.
        assertEquals(WorkerFace.WAITING_FOR_PM, FacePicks.workerFace("waiting"))
        assertEquals(WorkerFace.REGISTERED, FacePicks.workerFace("registered"))
        assertEquals(WorkerFace.NOT_REGISTERED, FacePicks.workerFace("none"))
        assertEquals(WorkerFace.NOT_REGISTERED, FacePicks.workerFace(null))
    }

    @Test
    fun m01RecognisedAsOneself() = check(own(0.80, recognised = "Worker A"), FaceOutcome.ACCEPTED, pick = false, failed = false)

    @Test
    fun m02NotRecognisedFromTheFloor() {
        // One's own check-in has no capture session: never a failed check that waits.
        check(own(0.30), FaceOutcome.ACCEPTED_FAILED_ATTEMPT, pick = false, failed = true)
        check(own(0.60), FaceOutcome.ACCEPTED_FAILED_ATTEMPT, pick = false, failed = true)
    }

    @Test
    fun m03BelowTheFloor() = check(own(0.2999), FaceOutcome.TO_PM, pick = false, failed = false)

    @Test
    fun m04RecognisedAsAnotherPerson() {
        val d = own(0.10, recognised = "Worker B")
        check(d, FaceOutcome.TO_PM_AND_HR, pick = false, failed = false)
        assertTrue(d.words, d.words.startsWith("Not sent"))
    }

    @Test
    fun m05NotRegisteredOnThisPhone() {
        // One's own check-in is never blocked by the pick limit: oneself is not a pick.
        val d = own(null)
        check(d, FaceOutcome.NOT_REGISTERED, pick = false, failed = false)
        assertTrue(d.words, "company system checks it" in d.words)
    }

    @Test
    fun m06NotLive() = check(own(0.90, recognised = "Worker A", live = false), FaceOutcome.TAKE_AGAIN, pick = false, failed = false)

    private fun synced(since: Long?) = FacePicks.synced(since?.let { now - it }, now, AppSettings.DAYS_WITHOUT_SYNC_STOP.default)

    @Test
    fun t01WithinTheLimit() {
        assertTrue(synced(0))
        assertTrue(synced(2 * day - 1))
    }

    @Test
    fun t03ASyncTimeAfterNow_isNotSynced() {
        // A sync time after now (a broken or changed clock) never counts as synced: nobody is marked.
        assertFalse(synced(-1))
        assertFalse(synced(-day))
    }

    @Test
    fun t02NoSyncMarksNobody() {
        assertFalse(synced(2 * day))
        assertFalse(synced(6 * day))
        // Never synced: nobody is marked either.
        assertFalse(synced(null))
        assertEquals(1 to 3, AppSettings.DAYS_WITHOUT_SYNC_STOP.min to AppSettings.DAYS_WITHOUT_SYNC_STOP.max)
    }
}
