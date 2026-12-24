package com.example.erp.app

import android.content.Context
import com.example.erp.core.AppSettings
import com.example.erp.core.KeyLoss
import com.example.erp.core.SignInConfig
import com.example.erp.core.Tracer
import java.time.Duration
import java.util.concurrent.TimeUnit
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowLooper
import org.robolectric.shadows.ShadowSystemClock

/** The fingerprint lock follows the settings in use (B44, B45), not a fixed number. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class LockSettingsTest {
    private val before = SettingsInUse.now

    @After
    fun restore() {
        SettingsInUse.now = before
        Session.lock()
    }

    @Test
    fun awayForTheSetMinutesLocksAndNotBefore() {
        SettingsInUse.now = AppSettings.DEFAULTS.with(AppSettings.LOCK_AWAY_MINUTES, 1)!!
        Session.open(ByteArray(32) { 7 })
        Session.left()
        ShadowSystemClock.advanceBy(Duration.ofSeconds(30))
        Session.back()
        assertEquals("30 seconds away: still open", true, Session.isOpen)
        Session.left()
        ShadowSystemClock.advanceBy(Duration.ofSeconds(61))
        Session.back()
        assertEquals("61 seconds away with 1 minute set: locked", false, Session.isOpen)
    }

    /** One minute away locks; the app is open and in front from now on. */
    private fun openWithOneMinute() {
        SettingsInUse.now = AppSettings.DEFAULTS.with(AppSettings.LOCK_AWAY_MINUTES, 1)!!
        Session.back()
        Session.open(ByteArray(32) { 7 })
    }

    private fun asleep(ms: Long) = ShadowSystemClock.simulateDeepSleep(Duration.ofMillis(ms))

    /** The MD, 24 Dec 2026: the time away is measured from when the app was last in front. */
    @Test
    fun theSetMinuteExactlyLocks() {
        openWithOneMinute()
        asleep(59_999)
        Session.left()
        Session.back()
        assertEquals("a millisecond before the minute: still open", true, Session.isOpen)
        asleep(60_000)
        Session.left()
        Session.back()
        assertEquals("the minute exactly: locked", false, Session.isOpen)
    }

    @Test
    fun theTimeAwayIsAddedUpOnce() {
        openWithOneMinute()
        asleep(40_000)
        Session.left()
        ShadowSystemClock.advanceBy(Duration.ofMillis(19_999))
        Session.back()
        assertEquals("counted once, and from nothing again after a return", true, Session.isOpen)
        asleep(40_000)
        Session.left()
        ShadowSystemClock.advanceBy(Duration.ofMillis(20_000))
        Session.back()
        assertEquals(false, Session.isOpen)
    }

    @Test
    fun theTimeAfterLeavingCounts() {
        openWithOneMinute()
        Session.left()
        asleep(59_999)
        Session.back()
        assertEquals(true, Session.isOpen)
        Session.left()
        asleep(60_000)
        Session.back()
        assertEquals(false, Session.isOpen)
    }

    /** The app stays away: the timer drops the key at the set minute. */
    @Test
    fun theTimerLocksAtTheSetMinute() {
        openWithOneMinute()
        asleep(40_000)
        Session.left()
        ShadowLooper.idleMainLooper(19_999, TimeUnit.MILLISECONDS)
        assertEquals(true, Session.isOpen)
        ShadowLooper.idleMainLooper(1, TimeUnit.MILLISECONDS)
        assertEquals(false, Session.isOpen)
        // Longer than the minute already: at once.
        openWithOneMinute()
        asleep(3_600_000)
        Session.left()
        ShadowLooper.idleMainLooper()
        assertEquals(false, Session.isOpen)
    }

    /** [Session.front] alone never ends a time away that has begun: the timer goes on. */
    @Test
    fun theTimerGoesOnUntilTheAppIsBack() {
        openWithOneMinute()
        Session.left()
        ShadowLooper.idleMainLooper(30_000, TimeUnit.MILLISECONDS)
        Session.front()
        ShadowLooper.idleMainLooper(29_999, TimeUnit.MILLISECONDS)
        assertEquals(true, Session.isOpen)
        ShadowLooper.idleMainLooper(1, TimeUnit.MILLISECONDS)
        assertEquals(false, Session.isOpen)
    }

    /** The app's own screen looks at the time away when it comes to the front. */
    @Test
    fun theAppsScreenAsksAgainAfterTheTimeAway() {
        val app = RuntimeEnvironment.getApplication()
        val account = Account(app, SignInConfig("https:" + "//erp.example.invalid", "client-1", "erp.example.invalid", "/signed-in"), "0.1.0", PhoneLock(app), Tracer())
        val one = listOf(Account::class.java to account, SignupDesk::class.java to SignupDesk(app, account, null, null, null, "erp.example.invalid", main = { it() }, worker = { it() }))
            .map { (type, made) -> type.getDeclaredField("one").apply { isAccessible = true } to made }
        val earlier = one.map { (field, _) -> field.get(null) }
        try {
            one.forEach { (field, made) -> field.set(null, made) }
            val screen = Robolectric.buildActivity(MainActivity::class.java).setup()
            openWithOneMinute()
            screen.pause()
            asleep(59_999)
            screen.resume()
            assertEquals("within the minute", true, Session.isOpen)
            screen.pause()
            asleep(60_000)
            screen.resume()
            assertEquals("after the minute", false, Session.isOpen)
            openWithOneMinute()
            screen.pause()
            asleep(60_000)
            screen.stop()
            screen.start()
            assertEquals("after the minute, once more", false, Session.isOpen)
            screen.resume().pause().stop().destroy()
        } finally {
            one.forEachIndexed { i, (field, _) -> field.set(null, earlier[i]) }
        }
    }

    @Test
    fun theSetNumberOfMissesErasesTheKey() {
        SettingsInUse.now = AppSettings.DEFAULTS.with(AppSettings.LOCK_MISSES, 3)!!
        val app = RuntimeEnvironment.getApplication()
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().clear().commit()
        val lock = PhoneLock(app)
        assertEquals(false, lock.countMiss())
        assertEquals(false, lock.countMiss())
        assertEquals(null, lock.loss)
        assertEquals("the third miss erases", true, lock.countMiss())
        assertEquals(KeyLoss.MISSES, lock.loss)
    }
}
