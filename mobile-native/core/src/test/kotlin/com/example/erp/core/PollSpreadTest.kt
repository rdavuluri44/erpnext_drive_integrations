package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in PollSpread.kt. */
class PollSpreadTest {
    @Test
    fun ps1TheLowEnd() = assertEquals(16_000L, PollSpread.of(20_000, 0.0))

    @Test
    fun ps2TheHighEnd() = assertTrue(PollSpread.of(20_000, Math.nextDown(1.0)) in 23_999L..24_000L)

    @Test
    fun ps3TheMiddle() = assertEquals(20_000L, PollSpread.of(20_000, 0.5))

    @Test
    fun ps4AFaultyNumberStaysInside() {
        assertEquals(16_000L, PollSpread.of(20_000, -3.0))
        assertEquals(24_000L, PollSpread.of(20_000, 7.0))
        assertEquals(20_000L, PollSpread.of(20_000, Double.NaN))
    }

    @Test
    fun ps5NeverUnderOneSecond() {
        assertEquals(1_000L, PollSpread.of(1_000, 0.0))
        assertEquals(1_000L, PollSpread.of(0, 0.5))
        assertEquals(1_000L, PollSpread.of(-5_000, 1.0))
    }
}
