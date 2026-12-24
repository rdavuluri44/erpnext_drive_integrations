package com.example.erp.face

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.test.junit4.v2.createComposeRule
import com.example.erp.app.CaptureRun
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** A capture that leaves the screen (Back, Again) marks its server check gone, so a late answer changes nothing. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class ForgetWhenGoneTest {
    @get:Rule
    val compose = createComposeRule()

    @Test
    fun aCaptureThatLeaves_isGone() {
        val first = TeamCheck(CaptureRun(), "W1")
        val second = TeamCheck(CaptureRun(), "W1")
        var key by mutableStateOf<Any>("capture 1")
        var shown by mutableStateOf(true)
        compose.setContent { if (shown) ForgetWhenGone(key, if (key == "capture 1") first else second) }
        compose.waitForIdle()
        assertFalse(first.gone)
        // Again: a new capture replaces it.
        key = "capture 2"
        compose.waitForIdle()
        assertTrue(first.gone)
        assertFalse(second.gone)
        // Back: the screen leaves.
        shown = false
        compose.waitForIdle()
        assertTrue(second.gone)
    }
}
