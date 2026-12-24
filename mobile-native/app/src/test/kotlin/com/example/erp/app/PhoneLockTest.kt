package com.example.erp.app

import android.os.Bundle
import androidx.fragment.app.FragmentActivity
import java.security.Signature
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.android.controller.ActivityController
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowLooper.idleMainLooper

/**
 * b122/b123: a fingerprint question opens one main-loop pass after it is asked (never inside an earlier question's
 * answer), with the main looper paused as Robolectric keeps it. Whatever ends it before that pass answers once, and
 * the prompt never opens; a screen that went, or that is stopped with its state saved, answers Cancelled.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class PhoneLockTest {
    private val answers = mutableListOf<LockResult>()
    private val screen: ActivityController<FragmentActivity> = Robolectric.buildActivity(FragmentActivity::class.java).setup()

    private fun ask(): () -> Unit =
        PhoneLock(RuntimeEnvironment.getApplication()).sign(
            screen.get(), "Make your key", Signature.getInstance("SHA256withECDSA"), { answers += it }, { LockResult.Confirmed }, what = "why",
        )

    /** androidx's prompt adds this fragment when it really opens. */
    private fun opened() = screen.get().supportFragmentManager.findFragmentByTag("androidx.biometric.BiometricFragment") != null

    @Test
    fun theQuestionOpensOnlyOnTheNextPass() {
        ask()
        assertFalse("not opened inside the call that asked", opened())
        assertTrue(answers.isEmpty())
        idleMainLooper()
        assertTrue("opened on the next pass", opened())
        assertTrue(answers.isEmpty())
    }

    @Test
    fun closedBeforeItOpensAnswersCancelledOnceAndNeverOpens() {
        val close = ask()
        close()
        assertEquals(listOf<LockResult>(LockResult.Cancelled), answers)
        idleMainLooper()
        close()
        idleMainLooper()
        assertFalse(opened())
        assertEquals("the caller is told once", listOf<LockResult>(LockResult.Cancelled), answers)
    }

    @Test
    fun aScreenThatWentAnswersCancelled() {
        val close = ask()
        screen.pause().stop().destroy()
        idleMainLooper()
        close()
        assertEquals(listOf<LockResult>(LockResult.Cancelled), answers)
    }

    @Test
    fun aStoppedScreenWithItsStateSavedAnswersCancelled() {
        val close = ask()
        screen.pause().stop().saveInstanceState(Bundle())
        assertFalse(screen.get().isDestroyed)
        idleMainLooper()
        assertFalse("androidx would refuse it and never answer", opened())
        close()
        assertEquals(listOf<LockResult>(LockResult.Cancelled), answers)
    }
}
