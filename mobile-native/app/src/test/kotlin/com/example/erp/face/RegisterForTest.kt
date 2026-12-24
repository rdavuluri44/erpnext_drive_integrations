package com.example.erp.face

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.sqrt

/**
 * The app's registrations (P155), through `Rules.registerFor`, which the registration `Session` calls for the app: every
 * request waits for the PM and names its maker, who may never approve it, whatever its kind. Synthetic faces only.
 */
class RegisterForTest {
    private val sup = "EMP-SUP"
    private val at = 10_000_000_000L

    /** A unit face along axis [i], or a mix of two axes with cosine [c] to axis [i]. */
    private fun axis(i: Int) = FloatArray(AURA_SIZE).also { it[i] = 1f }
    private fun mix(i: Int, j: Int, c: Double) = FloatArray(AURA_SIZE).also { it[i] = c.toFloat(); it[j] = sqrt(1 - c * c).toFloat() }

    private fun ask(reg: Rules.Reg): Request = (reg as? Rules.Reg.Ask)?.request ?: error("not sent to the PM: $reg")

    @Test
    fun aFirstRegistration_andTheSameWorkerRegisteredAgainWhileItWaits_stayFirstAndTheMakerNeverApproves() {
        val first = ask(Rules.registerFor(sup, "Worker A", listOf(axis(0), axis(0)), at, doubleArrayOf(0.1), emptyList(), emptyList(), emptyList()))
        assertEquals("first" to sup, first.kind to first.by)
        assertFalse(Rules.mayApprove(first, sup))
        // Registered again while it waits: still a first registration, still the maker's.
        val again = ask(Rules.registerFor(sup, "Worker A", listOf(axis(0), axis(0)), at + 1, doubleArrayOf(0.1), emptyList(), emptyList(), listOf(first)))
        assertEquals("first" to sup, again.kind to again.by)
        assertFalse("the maker never approves", Rules.mayApprove(again, sup))
        assertTrue("another person may", Rules.mayApprove(again, "EMP-PM"))
    }

    @Test
    fun aLookAlike_isTheMakersToo() {
        val a = Person("Worker A", listOf(axis(0)), doubleArrayOf(0.1), at - 1)
        // Between the floor (0.30) and the match line (0.45) against Worker A.
        val b = mix(0, 1, 0.40)
        val r = ask(Rules.registerFor(sup, "Worker B", listOf(b, b), at, doubleArrayOf(0.1), listOf(a), emptyList(), emptyList()))
        assertEquals("look_alike" to sup, r.kind to r.by)
        assertEquals("Worker A", r.lookAlike)
        assertFalse(Rules.mayApprove(r, sup))
    }

    @Test
    fun aReregistration_isTheMakersToo() {
        val a = Person("Worker A", listOf(axis(0)), doubleArrayOf(0.1), at - 86_400_000L)
        // Three failed attempts in 7 days, the last more than an hour after the first: re-registration is open.
        val fails = listOf(0L, 30 * 60_000L, 70 * 60_000L).map { Failure("Worker A", axis(0), at + it) }
        val r = ask(Rules.registerFor(sup, "Worker A", listOf(axis(0), axis(0)), at + 80 * 60_000L, doubleArrayOf(0.1), listOf(a), emptyList(), emptyList(), fails))
        assertEquals("reregistration" to sup, r.kind to r.by)
        assertFalse(Rules.mayApprove(r, sup))
    }

    @Test
    fun theRegistrationSession_usesRegisterFor_whenItsMakerIsSet() {
        // Rules.decide is the Session's decideRegistration: the app's (a maker) or the trial page's (none).
        val app = Rules.decide(sup, "Worker A", listOf(axis(0), axis(0)), at, doubleArrayOf(0.1), emptyList(), emptyList(), emptyList())
        assertEquals("first" to sup, ask(app).kind to ask(app).by)
        val trial = Rules.decide(null, "Worker A", listOf(axis(0), axis(0)), at, doubleArrayOf(0.1), emptyList(), emptyList(), emptyList())
        assertEquals(Rules.Reg.Save, trial)
    }

    @Test
    fun withoutAKnownMaker_nobodyApproves() {
        val r = Request("Worker A", axis(0), doubleArrayOf(0.1), at, null)
        assertFalse(Rules.mayApprove(r, "EMP-PM"))
        assertFalse(Rules.mayApprove(Request("Worker A", axis(0), doubleArrayOf(0.1), at, null, kind = "first", by = " "), "EMP-PM"))
        assertFalse(Rules.mayApprove(Request("Worker A", axis(0), doubleArrayOf(0.1), at, null, kind = "first", by = sup), null))
        assertTrue(runCatching { Rules.registerFor(" ", "Worker A", listOf(axis(0)), at, doubleArrayOf(0.1), emptyList(), emptyList(), emptyList()) }.isFailure)
    }
}
