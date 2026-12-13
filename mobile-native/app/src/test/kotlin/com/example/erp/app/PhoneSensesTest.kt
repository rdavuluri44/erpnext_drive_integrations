package com.example.erp.app

import android.location.Location
import android.location.LocationManager
import android.location.LocationRequest
import android.os.Looper
import android.os.SystemClock
import com.example.erp.core.NoPlace
import com.example.erp.core.PlaceRead
import java.time.Duration
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/**
 * b101 (the Samsung indoors, 12 Dec 2026): location on, allowed, the phone itself had a fix, yet the app asked only the
 * satellites and said "No location yet". The place is read from the fused provider, or satellites and network at once.
 * Made-up numbers only; no real place.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class PhoneSensesTest {
    private val context = RuntimeEnvironment.getApplication()
    private val manager = context.getSystemService(LocationManager::class.java)
    private val shadow = shadowOf(manager)
    private val answers = mutableListOf<PlaceRead>()

    @Before
    fun on() {
        lastHandedNs = Long.MIN_VALUE
        shadow.setLocationEnabled(true)
        shadow.setProviderEnabled(LocationManager.GPS_PROVIDER, true)
        shadow.setProviderEnabled(LocationManager.NETWORK_PROVIDER, true)
    }

    private fun fix(provider: String, accuracy: Float? = 15f, ageMs: Long = 0, mock: Boolean = false) = Location(provider).apply {
        latitude = 10.0
        longitude = 20.0
        accuracy?.let { this.accuracy = it }
        elapsedRealtimeNanos = SystemClock.elapsedRealtimeNanos() - ageMs * 1_000_000
        isMock = mock
    }

    /** A fix the phone already has (stored before anything asks). */
    private fun stored(location: Location) = shadow.simulateLocation(location)

    private fun read() = readPlace(context) { answers += it }

    private fun settle(ms: Long = 0) = shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(ms))

    private fun accuracy(at: Int) = (answers[at] as PlaceRead.Fix).accuracyM

    private fun looking(provider: String) = shadow.getLocationRequests(provider).isNotEmpty()

    @Test
    fun gpsSilentWhileTheNetworkAnswers_theNetworkFixIsTaken() {
        read()
        settle()
        assertTrue("no answer before a fix", answers.isEmpty())
        shadow.simulateLocation(fix(LocationManager.NETWORK_PROVIDER, accuracy = 14f))
        settle()
        assertEquals(14.0, accuracy(0), 0.0)
        assertFalse((answers.single() as PlaceRead.Fix).mock)
        settle(30_000)
        assertEquals("one answer only", 1, answers.size)
    }

    @Test
    fun theFusedProviderIsAskedForHighAccuracyWhenThePhoneHasIt() {
        shadow.setProviderEnabled(LocationManager.FUSED_PROVIDER, true)
        read()
        settle()
        assertEquals(LocationRequest.QUALITY_HIGH_ACCURACY, shadow.getLocationRequests(LocationManager.FUSED_PROVIDER).single().quality)
        assertFalse("only the fused provider", looking(LocationManager.GPS_PROVIDER) || looking(LocationManager.NETWORK_PROVIDER))
        shadow.simulateLocation(fix(LocationManager.FUSED_PROVIDER, accuracy = 14f))
        settle()
        assertEquals(14.0, accuracy(0), 0.0)
    }

    /** Review of c79f127a: a rough network fix first leaves the satellites looking; the next read gets their fix. */
    @Test
    fun aRoughFixFirst_theSatellitesKeepLooking_andTheNextReadGetsTheirFix() {
        read()
        settle()
        shadow.simulateLocation(fix(LocationManager.NETWORK_PROVIDER, accuracy = 900f))
        settle()
        assertEquals(900.0, accuracy(0), 0.0)
        assertTrue("the satellites still look", looking(LocationManager.GPS_PROVIDER))
        settle(2_000)
        shadow.simulateLocation(fix(LocationManager.GPS_PROVIDER, accuracy = 8f))
        settle()
        assertEquals("a late fix is not a second answer", 1, answers.size)
        assertFalse("a satellite fix ends the request", looking(LocationManager.GPS_PROVIDER))
        read()
        assertEquals(8.0, accuracy(1), 0.0)
    }

    /** Review of c79f127a: a read again (after "not exact enough") never gets the fix it just had back from storage. */
    @Test
    fun aReadAgainDoesNotGetTheSameStoredFixBack() {
        read()
        settle()
        shadow.simulateLocation(fix(LocationManager.NETWORK_PROVIDER, accuracy = 900f))
        settle()
        read()
        assertEquals("asked afresh, not the stored 900 m again", 1, answers.size)
    }

    @Test
    fun aSatelliteFixEndsEveryRequest() {
        read()
        settle()
        shadow.simulateLocation(fix(LocationManager.GPS_PROVIDER, accuracy = 8f))
        settle()
        assertEquals(8.0, accuracy(0), 0.0)
        assertFalse(looking(LocationManager.GPS_PROVIDER) || looking(LocationManager.NETWORK_PROVIDER))
    }

    /** Review of c79f127a: one CancellationSignal per request; at the time limit none is left looking. */
    @Test
    fun locationOnButNoFixInTime_isNoFix_andNothingKeepsLooking() {
        read()
        settle(20_000)
        assertEquals(PlaceRead.Missing(NoPlace.NO_FIX), answers.single())
        assertFalse(looking(LocationManager.GPS_PROVIDER) || looking(LocationManager.NETWORK_PROVIDER))
    }

    @Test
    fun oneProviderWithNothing_theOtherIsStillWaitedFor() {
        read()
        settle()
        shadow.setProviderEnabled(LocationManager.GPS_PROVIDER, false)
        settle()
        assertTrue("no answer while the network still looks", answers.isEmpty())
        shadow.simulateLocation(fix(LocationManager.NETWORK_PROVIDER, accuracy = 30f))
        settle()
        assertEquals(30.0, accuracy(0), 0.0)
    }

    @Test
    fun locationOff_isLocationOff() {
        shadow.setLocationEnabled(false)
        read()
        assertEquals(PlaceRead.Missing(NoPlace.LOCATION_OFF), answers.single())
    }

    @Test
    fun aMadeUpFixIsStillMarked() {
        read()
        settle()
        shadow.simulateLocation(fix(LocationManager.NETWORK_PROVIDER, mock = true))
        settle()
        assertTrue((answers.single() as PlaceRead.Fix).mock)
    }

    @Test
    fun aFixWithoutAccuracyIsNeverExact() {
        read()
        settle()
        shadow.simulateLocation(fix(LocationManager.GPS_PROVIDER, accuracy = null))
        settle()
        assertEquals(100_000.0, accuracy(0), 0.0)
    }

    @Test
    fun aRecentStoredFixIsTaken() {
        stored(fix(LocationManager.NETWORK_PROVIDER, accuracy = 20f, ageMs = 29_000))
        read()
        assertEquals("at once, from storage", 20.0, accuracy(0), 0.0)
    }

    /** The stored-fix checks answer at once; anything later came from asking the phone, so nothing is settled here. */
    @Test
    fun aStoredFixOlderThan30sIsNotTaken() {
        stored(fix(LocationManager.NETWORK_PROVIDER, accuracy = 20f, ageMs = 31_000))
        read()
        assertTrue(answers.isEmpty())
    }

    @Test
    fun aStoredFixFromTheFutureIsNotTaken() {
        stored(fix(LocationManager.NETWORK_PROVIDER, accuracy = 20f, ageMs = -5_000))
        read()
        assertTrue(answers.isEmpty())
    }

    @Test
    fun aStoredFixWithoutAccuracyIsNotTaken() {
        stored(fix(LocationManager.NETWORK_PROVIDER, accuracy = null, ageMs = 15_000))
        read()
        assertTrue(answers.isEmpty())
    }

    /** b103: the phone answering a new ask with the fix it handed on before is no answer; the satellites decide. */
    @Test
    fun theSameFixAgainFromTheAsk_isNoAnswer() {
        read()
        settle()
        val rough = fix(LocationManager.NETWORK_PROVIDER, accuracy = 900f)
        shadow.simulateLocation(rough)
        settle()
        read() // the stored 900 m is not taken; the phone's ask gives the same fix back from its own cache
        settle()
        shadow.simulateLocation(rough)
        settle()
        assertEquals("the handed-on fix again is no answer", 1, answers.size)
        settle(2_000)
        shadow.simulateLocation(fix(LocationManager.GPS_PROVIDER, accuracy = 8f))
        settle()
        assertEquals(8.0, accuracy(1), 0.0)
    }

    @Test
    fun aStoredFixOnTheFusedPathIsTaken() {
        shadow.setProviderEnabled(LocationManager.FUSED_PROVIDER, true)
        stored(fix(LocationManager.FUSED_PROVIDER, accuracy = 12f, ageMs = 15_000))
        read()
        assertEquals(12.0, accuracy(0), 0.0)
    }

    @Test
    fun aMadeUpStoredFixIsStillMarked() {
        stored(fix(LocationManager.NETWORK_PROVIDER, ageMs = 15_000, mock = true))
        read()
        assertTrue((answers.single() as PlaceRead.Fix).mock)
    }

    @Test
    fun satellitesAndNetworkBothWithNothing_isNoFixBeforeTheTimeLimit() {
        read()
        settle()
        shadow.setProviderEnabled(LocationManager.GPS_PROVIDER, false)
        shadow.setProviderEnabled(LocationManager.NETWORK_PROVIDER, false)
        settle()
        assertEquals(PlaceRead.Missing(NoPlace.NO_FIX), answers.single())
    }

    @Test
    fun aFixAfterTheTimeLimitIsNotMarkedAsHandedOn() {
        read()
        settle(20_000)
        assertEquals(PlaceRead.Missing(NoPlace.NO_FIX), answers.single())
        shadow.simulateLocation(fix(LocationManager.GPS_PROVIDER, accuracy = 8f))
        settle()
        assertEquals(Long.MIN_VALUE, lastHandedNs)
        read()
        assertEquals("the late fix is found stored", 8.0, accuracy(1), 0.0)
    }

    /** An answer at once (a stored fix) leaves nothing busy: the next read asks the phone. */
    @Test
    fun anAnswerAtOnceLeavesNothingBusy() {
        stored(fix(LocationManager.NETWORK_PROVIDER, accuracy = 20f, ageMs = 15_000))
        read()
        assertEquals(1, answers.size)
        read()
        settle()
        assertTrue(looking(LocationManager.GPS_PROVIDER) && looking(LocationManager.NETWORK_PROVIDER))
        shadow.simulateLocation(fix(LocationManager.GPS_PROVIDER, accuracy = 8f))
        settle()
        assertEquals(8.0, accuracy(1), 0.0)
    }

    /** b103 review: the fused provider keeps looking past the fix handed on before, and stops at the answer. */
    @Test
    fun fusedGivesTheSameFixAgainThenANewerOne_theNewerIsHandedOn() {
        shadow.setProviderEnabled(LocationManager.FUSED_PROVIDER, true)
        read()
        settle()
        val first = fix(LocationManager.FUSED_PROVIDER, accuracy = 30f)
        shadow.simulateLocation(first)
        settle()
        assertEquals(30.0, accuracy(0), 0.0)
        assertFalse("removed at the answer", looking(LocationManager.FUSED_PROVIDER))
        read()
        settle()
        shadow.simulateLocation(first)
        settle()
        assertEquals("the same fix again is no answer", 1, answers.size)
        assertTrue("still looking", looking(LocationManager.FUSED_PROVIDER))
        settle(2_000)
        shadow.simulateLocation(fix(LocationManager.FUSED_PROVIDER, accuracy = 10f))
        settle()
        assertEquals(10.0, accuracy(1), 0.0)
        assertFalse(looking(LocationManager.FUSED_PROVIDER))
    }

    @Test
    fun fusedWithNothingInTime_isNoFix_andTheListenerIsRemoved() {
        shadow.setProviderEnabled(LocationManager.FUSED_PROVIDER, true)
        read()
        settle(20_000)
        assertEquals(PlaceRead.Missing(NoPlace.NO_FIX), answers.single())
        assertFalse(looking(LocationManager.FUSED_PROVIDER))
    }

    /** b103 review: a fix timed in the future is no answer, so it cannot block every later fix. */
    @Test
    fun aFixTimedInTheFutureIsNoAnswer_andLaterFixesStillCome() {
        read()
        settle()
        shadow.simulateLocation(fix(LocationManager.NETWORK_PROVIDER, accuracy = 20f, ageMs = -60_000))
        settle()
        assertTrue(answers.isEmpty())
        settle(1_000)
        shadow.simulateLocation(fix(LocationManager.GPS_PROVIDER, accuracy = 8f))
        settle()
        assertEquals(8.0, accuracy(0), 0.0)
        assertTrue(lastHandedNs <= SystemClock.elapsedRealtimeNanos())
    }

    /** b103 review: the same fix ignored, then the satellites with nothing: no early "no fix"; the time limit decides. */
    @Test
    fun anIgnoredFixAndSatellitesWithNothing_noEarlyNoFix() {
        read()
        settle()
        shadow.simulateLocation(fix(LocationManager.NETWORK_PROVIDER, accuracy = 900f))
        settle()
        read() // the phone's own cache gives the same 900 m back: ignored
        settle()
        shadow.setProviderEnabled(LocationManager.GPS_PROVIDER, false)
        settle()
        assertEquals("no early answer", 1, answers.size)
        settle(20_000)
        assertEquals(PlaceRead.Missing(NoPlace.NO_FIX), answers[1])
    }
}
