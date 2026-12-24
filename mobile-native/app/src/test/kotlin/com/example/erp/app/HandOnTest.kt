package com.example.erp.app

import com.example.erp.core.Cue
import com.example.erp.core.HeldStep
import com.example.erp.core.ServerCue
import com.example.erp.core.StepWatch
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test

/** b136 (O47, O48): the camera without the face files hands a photo on only with a step answered before it and still usable. */
class HandOnTest {
    private val step = HeldStep(ServerCue("cue-1", Cue.BLINK, 30), 1_000, 1_200)
    private val handed = mutableListOf<Pair<String?, HeldStep?>>()
    private val onStepped = { photo: String?, held: HeldStep? -> handed += photo to held }

    @Test
    fun aPhotoTakenAfterTheStepGoesOnWithIt() {
        val watch = StepWatch().apply { got(step) }
        assertTrue(handOn(watch, 1_300, 1_400, "photo", onStepped))
        assertEquals(1, handed.size)
        assertSame(step, handed[0].second)
    }

    @Test
    fun aPhotoTakenBeforeTheStepsAnswerIsNeverHandedOn() {
        val watch = StepWatch().apply { got(step) }
        assertFalse(handOn(watch, 1_100, 1_400, "photo", onStepped))
        assertTrue(handed.isEmpty())
    }

    @Test
    fun aStepRunOutOrNoneHandsNothingOn() {
        val watch = StepWatch().apply { got(step) }
        assertFalse("2 s or less left", handOn(watch, 1_300, 1_000 + 28_000, "photo", onStepped))
        assertFalse("no step", handOn(StepWatch(), 1_300, 1_400, "photo", onStepped))
        assertTrue(handed.isEmpty())
    }
}
