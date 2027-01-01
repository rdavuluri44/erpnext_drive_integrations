package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDateTime

/** One test per row of the path table in Recovery.kt (R, L and A rows). Times are on the steady clock, in ms. */
class RecoveryTest {
    private val open = true

    /** The passes [rule] gives at each of [times]. */
    private fun passes(rule: Recovery, vararg times: Long): List<Long> = times.filter { rule.pass(it, open) }

    /** A pass now, so the next ones are timed from here. */
    private fun started(): Recovery = Recovery().apply { known(true); arrived(0); assertTrue(pass(0, open)) }

    /** What was read before helps on after no connection, "wait" and a failing server; never after a refusal, whatever its status. */
    @Test
    fun aRefusalEndsWhatWasReadBefore() {
        val coded = mapOf("code" to "refused")
        for (kept in listOf(Reply.NoConnection("no signal"), Reply.Answer(429), Reply.Answer(500), Reply.Answer(503))) assertEquals(kept.toString(), true, Recovery.keeps(kept))
        for (ended in listOf(
            Reply.Answer(401), Reply.Answer(403), Reply.Answer(404), Reply.Answer(417), Reply.Answer(417, fields = coded),
            Reply.Answer(429, fields = coded), Reply.Answer(503, fields = coded), Reply.Unsafe("SSLPeerUnverifiedException"),
        )) assertEquals(ended.toString(), false, Recovery.keeps(ended))
    }

    /** R13, R15: the admin's lists and Files: only no connection and a 429 without a code. */
    @Test
    fun r15WhatAnAdminListWaitsFor() {
        assertEquals(Why.NO_CONNECTION, Recovery.waits(Reply.NoConnection("no signal")))
        assertEquals(Why.SLOW_DOWN, Recovery.waits(Reply.Answer(429)))
        for (other in listOf(
            Reply.Answer(200), Reply.Answer(429, fields = mapOf("code" to "rate_limited")), Reply.Answer(417, fields = mapOf("code" to "refused")),
            Reply.Answer(417), Reply.Answer(503), Reply.Answer(403), Reply.Answer(401), Reply.Unsafe("SSLPeerUnverifiedException"),
        )) assertEquals(other.toString(), null, Recovery.waits(other))
    }

    @Test
    fun r1_aReturnedNetworkIsOnePassTwoSecondsLaterAndAFlappingOneIsOne() {
        val rule = Recovery().apply { known(false) }
        rule.network(true, 10_000)
        assertEquals(listOf(12_000L), passes(rule, 11_000, 12_000, 13_000))
        // Back, lost, back again within the 2 s: one pass, 2 s after the last return.
        rule.network(false, 20_000)
        rule.network(true, 20_500)
        rule.network(false, 21_000)
        rule.network(true, 21_500)
        assertEquals(listOf(23_500L), passes(rule, 22_500, 23_000, 23_500, 24_000, 30_000))
    }

    @Test
    fun r2_startUnlockOrReturnIsAPassNow() {
        val rule = Recovery()
        assertFalse("nothing due, nothing goes", rule.pass(0, open))
        rule.arrived(5_000)
        assertTrue(rule.pass(5_000, open))
        assertFalse("one pass, not two", rule.pass(5_000, open))
    }

    @Test
    fun r3_aLockedAppPassesNothingAndTheUnlockFires() {
        val rule = Recovery().apply { known(false) }
        rule.network(true, 0)
        assertFalse(rule.pass(2_000, open = false))
        assertFalse(rule.pass(60_000, open = false))
        // Unlocked: what was due goes now.
        assertTrue(rule.pass(60_001, open))
    }

    @Test
    fun r4_neverMoreThanOnePassEveryTwoSeconds() {
        val rule = started()
        rule.arrived(500)
        assertFalse(rule.pass(500, open))
        assertFalse(rule.pass(1_999, open))
        assertTrue("held, then sent once the gap is over", rule.pass(2_000, open))
        // A screen failing at once after each pass: never a tight loop.
        rule.failing(true, 2_100)
        assertFalse(rule.pass(2_100, open))
        assertFalse(rule.pass(6_999, open))
    }

    @Test
    fun r5_aScreenStillFailingWaitsFiveFifteenSixtyThenFiveMinutes() {
        val rule = started()
        var now = 0L
        val waits = mutableListOf<Long>()
        repeat(6) {
            rule.failing(true, now)
            val failedAt = now
            while (!rule.pass(now, open)) now += 100
            waits += now - failedAt
        }
        assertEquals(listOf(5_000L, 15_000L, 60_000L, 300_000L, 300_000L, 300_000L), waits)
        // Failing all along (not told again) is one failure: no second wait is added.
        rule.failing(true, now)
        rule.failing(true, now + 1)
        assertFalse(rule.pass(now + 299_999, open))
        assertTrue(rule.pass(now + 300_000, open))
    }

    @Test
    fun r6_aMinuteWithoutFailuresStartsTheWaitsAgain() {
        val rule = started()
        rule.failing(true, 0)
        assertTrue(rule.pass(5_000, open))
        rule.failing(true, 5_100)
        assertTrue(rule.pass(20_100, open))
        // Fixed for a short while (a reading on its way): the waits go on.
        rule.failing(false, 20_200)
        rule.failing(true, 21_000)
        assertFalse(rule.pass(80_999, open))
        assertTrue("60 s, the third wait", rule.pass(81_000, open))
        // Fixed for a minute: 5 s again.
        rule.failing(false, 82_000)
        rule.failing(true, 142_000)
        assertTrue(rule.pass(147_000, open))
    }

    @Test
    fun r7_timedPassesWaitForTheNetworkButArrivingStillFires() {
        val rule = started()
        rule.network(false, 100)
        rule.failing(true, 1_000)
        assertFalse("no network: the retry waits", rule.pass(10_000, open))
        assertFalse(rule.pass(400_000, open))
        rule.arrived(400_100)
        assertTrue("an arrival is the person's: it fires", rule.pass(400_100, open))
        rule.failing(true, 400_200)
        rule.network(true, 401_000)
        assertTrue("the return fires 2 s later", rule.pass(403_000, open))
    }

    @Test
    fun r8_theStateAtTheStartOrToldAgainIsNoPass() {
        val rule = Recovery()
        rule.known(true)
        rule.network(true, 0)
        rule.network(true, 5_000)
        assertFalse(rule.pass(10_000, open))
        // Unknown at the start, then validated: no pass either way when it was known validated already.
        val fresh = Recovery().apply { known(true) }
        fresh.network(true, 0)
        assertFalse(fresh.pass(3_000, open))
    }

    @Test
    fun r9_slowOnceTheFastTriesAreUsedUp() {
        val rule = started()
        var now = 0L
        val slow = mutableListOf<Boolean>()
        repeat(4) {
            rule.failing(true, now)
            slow += rule.slow
            while (!rule.pass(now, open)) now += 1_000
        }
        assertEquals(listOf(false, false, false, true), slow)
    }

    @Test
    fun r12_slowAlsoAfterAMinuteOfFailingWhateverTheStep() {
        val rule = started()
        // A network the phone never marks validated: the timed passes wait, so the step never moves on.
        rule.network(false, 100)
        rule.failing(true, 1_000)
        assertFalse(rule.slow)
        rule.failing(true, 60_999)
        assertFalse(rule.slow)
        rule.failing(true, 61_000)
        assertTrue("a minute of failing: the quiet Try again", rule.slow)
        rule.arrived(62_000)
        assertFalse("an arrival starts again", rule.slow)
    }

    @Test
    fun r14_theAppsOwnRecoveryIsSpreadButAnArrivalIsNow() {
        // A source that always gives the top: 2 s + 10 s after a return, each wait 1.3 times.
        val rule = Recovery(Spread { 0.999999 }).apply { known(false) }
        rule.network(true, 0)
        assertEquals(11_999L, (1..13_000L).first { rule.pass(it, open) })
        var now = 20_000L
        val waits = mutableListOf<Long>()
        repeat(4) {
            rule.failing(true, now)
            val failedAt = now
            while (!rule.pass(now, open)) now += 1
            waits += now - failedAt
        }
        assertEquals(listOf(6_499L, 19_499L, 77_999L, 389_999L), waits)
        // Two phones: the same return, two different times.
        val times = listOf(1, 2).map { seed ->
            val r = Recovery(Spread(kotlin.random.Random(seed)::nextDouble)).apply { known(false); network(true, 0) }
            (1..13_000L).first { r.pass(it, open) }
        }
        assertTrue(times.all { it in 2_000L..12_000L })
        assertTrue(times[0] != times[1])
        // The arrival (start, unlock, back in front) is never spread.
        val arrived = Recovery(Spread { 0.999999 }).apply { known(true) }
        arrived.arrived(50_000)
        assertTrue(arrived.pass(50_000, open))
    }

    @Test
    fun r15_theServersWaitIsOnePassAtItsEnd() {
        val rule = Recovery().apply { known(true) }
        // A held reading fails at 1 s; the hold has 30 s to go, told at every tick.
        rule.failing(true, 1_000)
        for (now in 1_000L until 31_000L step 1_000) {
            rule.held(31_000 - now, now)
            assertFalse("no pass during the hold ($now)", rule.pass(now, open))
        }
        assertTrue("one pass at the hold's end", rule.pass(31_000, open))
        rule.held(0, 32_000)
        assertFalse("a hold that is over sets nothing", (32_000L..34_000L).any { rule.pass(it, open) })
        // Locked at the end: none until the unlock (R3); a known lost network: none until its return (R7).
        val locked = Recovery().apply { known(true); held(5_000, 0) }
        assertFalse(locked.pass(5_000, false))
        assertTrue(locked.pass(6_000, true))
        val lost = Recovery().apply { known(false); held(5_000, 0) }
        assertFalse(lost.pass(5_000, open))
        // A later hold moves the pass to its end; an earlier one does not bring it forward.
        val two = Recovery().apply { known(true); held(10_000, 0); held(2_000, 1_000) }
        assertFalse(two.pass(9_999, open))
        assertTrue(two.pass(10_000, open))
        // The words: check the connection without one; for the rest that the app tries, until its tries slowed down.
        assertEquals("Check your connection.", Recovery.byItself(Why.NO_CONNECTION, slow = true))
        for (why in listOf(Why.SLOW_DOWN, Why.SERVER_FAILED)) {
            assertEquals("Didn't work. Trying...", Recovery.byItself(why))
            assertEquals("Didn't work.", Recovery.byItself(why, slow = true))
        }
        assertEquals(Recovery.BY_ITSELF, Recovery.byItself(Why.NO_CONNECTION))
    }

    @Test
    fun r13_onlyTheConnectionOrAServerFailureIsReadAgain() {
        assertTrue(Recovery.retries(Reply.NoConnection("timeout")))
        assertTrue(Recovery.retries(Reply.Answer(500)))
        assertTrue(Recovery.retries(Reply.Answer(502, message = "Bad gateway")))
        assertFalse("a refusal with its code", Recovery.retries(Reply.Answer(417, fields = mapOf("code" to "face_part_not_granted"))))
        assertFalse(Recovery.retries(Reply.Answer(403, fields = mapOf("code" to "not_allowed"))))
        assertFalse(Recovery.retries(Reply.Answer(403)))
        assertFalse(Recovery.retries(Reply.Answer(404)))
        assertFalse(Recovery.retries(Reply.Answer(401)))
        assertFalse(Recovery.retries(Reply.Answer(503, fields = mapOf("code" to "not_available"))))
        assertFalse("a good answer", Recovery.retries(Reply.Answer(200, fields = mapOf("ok" to "false"))))
    }

    @Test
    fun r10_aReturnOrAnArrivalStartsTheWaitsAgain() {
        for (fresh in listOf<(Recovery, Long) -> Unit>({ rule, at -> rule.network(false, at); rule.network(true, at + 1) }, { rule, at -> rule.arrived(at) })) {
            val rule = started()
            var now = 0L
            repeat(4) {
                rule.failing(true, now)
                while (!rule.pass(now, open)) now += 1_000
            }
            assertTrue(rule.slow)
            fresh(rule, now + 10_000)
            assertFalse(rule.slow)
            while (!rule.pass(now, open)) now += 1_000
            rule.failing(true, now)
            assertFalse("5 s again", rule.pass(now + 4_999, open))
            assertTrue(rule.pass(now + 5_000, open))
        }
    }

    @Test
    fun r11_onlyNoConnectionAndServerFailuresAreReadAgainByThemselves() {
        assertEquals("b56: and a 429 (Why.SLOW_DOWN)", setOf(Why.NO_CONNECTION, Why.SERVER_FAILED, Why.SLOW_DOWN), Why.entries.filter(Recovery::auto).toSet())
    }

    private val now = LocalDateTime.of(2026, 12, 6, 9, 0)
    private fun fix(accuracy: Double) = PlaceRead.Fix(17.0, 78.0, accuracy, now)

    @Test
    fun l1_aPlaceBeingReadAsksNothingMore() {
        assertEquals(PlaceNext.WAIT, Recovery.placeNext(null, null, 0))
        assertNull(Recovery.placeWaiting(PlaceNext.WAIT, null))
        assertEquals("Finding your location…", Recovery.FINDING)
    }

    @Test
    fun l2_aGoodFixIsDone() {
        for (kind in listOf(PlaceKind.INSIDE, PlaceKind.NO_FENCE)) assertEquals(PlaceNext.DONE, Recovery.placeNext(fix(5.0), kind, 1_000))
    }

    @Test
    fun l3_aMadeUpFixIsDone() {
        assertEquals(PlaceNext.DONE, Recovery.placeNext(fix(5.0).copy(mock = true), PlaceKind.MADE_UP, 1_000))
    }

    @Test
    fun l4_inexactOrOutsideWithinTheWindowIsAskedSoon() {
        for (kind in listOf(PlaceKind.INEXACT, PlaceKind.OUTSIDE)) assertEquals(PlaceNext.SOON, Recovery.placeNext(fix(80.0), kind, 19_999))
        assertEquals("Still finding your location…", Recovery.placeWaiting(PlaceNext.SOON, fix(80.0)))
    }

    @Test
    fun l5_inexactOrOutsideAfterTheWindowWaitsForAPass() {
        for (kind in listOf(PlaceKind.INEXACT, PlaceKind.OUTSIDE)) assertEquals(PlaceNext.ON_PASS, Recovery.placeNext(fix(80.0), kind, 20_000))
        assertEquals(Recovery.STILL_FINDING, Recovery.placeWaiting(PlaceNext.ON_PASS, fix(80.0)))
    }

    @Test
    fun l6_locationSwitchedOffIsCheckedAgainSoon() {
        val off = PlaceRead.Missing(NoPlace.LOCATION_OFF)
        assertEquals(PlaceNext.SOON, Recovery.placeNext(off, PlaceKind.MISSING, 600_000))
        assertEquals("It is read by itself once location is switched on.", Recovery.placeWaiting(PlaceNext.SOON, off))
    }

    @Test
    fun l7_noFixInTheWindowWaitsForAPass() {
        val none = PlaceRead.Missing(NoPlace.NO_FIX)
        assertEquals(PlaceNext.ON_PASS, Recovery.placeNext(none, PlaceKind.MISSING, 20_000))
        assertEquals("The app keeps looking by itself.", Recovery.placeWaiting(PlaceNext.ON_PASS, none))
    }

    @Test
    fun l8_notAllowedOrChosenWithoutIsThePersons() {
        for (why in listOf(NoPlace.PERMISSION_REFUSED, NoPlace.CHOSEN)) {
            assertEquals(PlaceNext.DONE, Recovery.placeNext(PlaceRead.Missing(why), PlaceKind.MISSING, 0))
            assertNull(Recovery.placeWaiting(PlaceNext.DONE, PlaceRead.Missing(why)))
        }
    }

    @Test
    fun l9_aNewerFixReplacesTheShownOneUnlessItIsNotExactEnoughAndTheShownOneIs() {
        val inexact = { fix: PlaceRead.Fix -> fix.accuracyM > 50.0 }
        // Walking up to the site: outside at 6 m, then inside at 10 m is the newer place, so inside.
        val outside = fix(6.0)
        val inside = fix(10.0)
        assertSame(inside, Recovery.better(outside, inside, inexact))
        val rough = fix(80.0)
        val fine = fix(8.0)
        assertSame(fine, Recovery.better(rough, fine, inexact))
        assertSame("a rough fix never replaces an exact one", fine, Recovery.better(fine, rough, inexact))
        val rougher = fix(120.0)
        assertSame("both rough: the newer", rougher, Recovery.better(rough, rougher, inexact))
        assertSame(rough, Recovery.better(rough, PlaceRead.Missing(NoPlace.NO_FIX), inexact))
        val off = PlaceRead.Missing(NoPlace.LOCATION_OFF)
        assertSame(rough, Recovery.better(off, rough, inexact))
        assertSame(off, Recovery.better(null, off, inexact))
    }

    @Test
    fun a1_doneMeansItArrived() {
        assertEquals(LostNext.ARRIVED, Recovery.lost(RequestStatus(true, RequestProgress.DONE, 90)))
        assertEquals("It arrived and is saved once. See My days.", Recovery.arrived("My days"))
    }

    @Test
    fun a2_stillRunningOrUnreadableIsAskedAgain() {
        assertEquals(LostNext.ASK_AGAIN, Recovery.lost(RequestStatus(true, RequestProgress.IN_PROGRESS, 90)))
        assertEquals(LostNext.ASK_AGAIN, Recovery.lost(null))
    }

    @Test
    fun a3_notReceivedIsLeftToThePerson() {
        assertEquals(LostNext.PERSON, Recovery.lost(RequestStatus(false, RequestProgress.NOT_RECEIVED, 90)))
        assertTrue(Recovery.NOT_RECEIVED.contains("Try again"))
    }
}
