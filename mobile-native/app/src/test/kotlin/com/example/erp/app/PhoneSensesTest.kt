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
}
