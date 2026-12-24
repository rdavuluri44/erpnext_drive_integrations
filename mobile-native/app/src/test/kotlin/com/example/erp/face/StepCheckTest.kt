package com.example.erp.face

import com.example.erp.app.StepAsk
import com.example.erp.core.Cue
import com.example.erp.core.HeldStep
import com.example.erp.core.ServerCue
import com.example.erp.core.StepWatch
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * b136 with the face files: the session reads nothing before the step is given (O45), the camera asks nothing once it
 * closed and drops a late answer (review 3), the person's "Again" is marked as theirs (review 4), and an accepted
 * capture goes on only with a step answered before its first reading (O48).
 */
class StepCheckTest {
    private val step = HeldStep(ServerCue("cue-1", Cue.BLINK, 30), 1_000, 1_200)

    /** A step source that counts its asks and keeps each answer for the test to give. */
    private class Source : StepAsk {
        val asks = mutableListOf<Boolean>()
        val answers = mutableListOf<(HeldStep?) -> Unit>()
        override fun ask(byPerson: Boolean, done: (HeldStep?) -> Unit) {
            asks += byPerson
            answers += done
        }
    }

    @Test
    fun noReadingBeforeTheStepIsGiven() {
        assertEquals(StepGate.WAIT, stepGate(watching = true, cue = null, given = null, step = Step.LOOK))
        assertEquals(StepGate.TAKE, stepGate(watching = true, cue = null, given = Step.BLINK_ONCE, step = Step.LOOK))
        assertEquals("the step is in the plan", StepGate.GO, stepGate(watching = true, cue = Step.BLINK_ONCE, given = Step.BLINK_ONCE, step = Step.LOOK))
        assertEquals("no watch: as before", StepGate.GO, stepGate(watching = false, cue = null, given = null, step = Step.LOOK))
        assertEquals(StepGate.GO, stepGate(watching = true, cue = null, given = null, step = Step.AGAIN))
    }

    @Test
    fun aClosedCameraAsksAndCountsNothing_andALateAnswerChangesNothing() {
        val watch = StepWatch()
        val asker = StepAsker(watch)
        val source = Source()
        val got = mutableListOf<HeldStep>()
        var none = 0
        asker.ask(source, { got += it }) { none++ }
        assertEquals(1, source.asks.size)
        // The camera closes before the answer: the answer is dropped.
        asker.alive = false
        source.answers[0](step)
        assertTrue(got.isEmpty())
        assertNull(watch.held)
        // A renew posted after the close asks nothing (so nothing is counted).
        asker.ask(source, { got += it }) { none++ }
        assertEquals(1, source.asks.size)
        assertEquals(0, none)
    }

    @Test
    fun thePersonsAgainMarksOnlyTheNextAsk() {
        val watch = StepWatch()
        val asker = StepAsker(watch)
        val source = Source()
        asker.personAgain = true
        asker.ask(source, {}) {}
        asker.ask(source, {}) {}
        assertEquals(listOf(true, false), source.asks)
        source.answers[0](step)
        assertSame(step, watch.held)
    }

    @Test
    fun anAcceptedCaptureGoesOnOnlyWithTheStepBeforeItsFirstReading() {
        val watch = StepWatch().apply { got(step) }
        val good = Check(own = true, byName = false, team = null).apply { good = true }
        assertSame(step, handOffStep(good, watch, 1_300, Cue.BLINK, 1_400))
        assertNull("read before the step's answer", handOffStep(good, watch, 1_100, Cue.BLINK, 1_400))
        assertNull("no reading", handOffStep(good, watch, null, Cue.BLINK, 1_400))
        assertNull("another step", handOffStep(good, watch, 1_300, Cue.TURN_LEFT, 1_400))
        assertNull("run out", handOffStep(good, watch, 1_300, Cue.BLINK, 1_000 + 28_000))
        val notYet = Check(own = true, byName = false, team = null)
        assertNull("not accepted", handOffStep(notYet, watch, 1_300, Cue.BLINK, 1_400))
    }
}
