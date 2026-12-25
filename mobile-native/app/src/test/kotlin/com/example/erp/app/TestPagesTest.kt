package com.example.erp.app

import android.app.Activity
import android.view.View
import android.view.WindowManager
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.test.junit4.v2.createComposeRule
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/**
 * The pages a test build lets be pictured (MD, 24 Dec 2026): exactly four, and none in a real build. Which screens name
 * them is held by tests/test_mobile_native.py.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class TestPagesTest {
    @get:Rule
    val compose = createComposeRule()

    private var view: View? = null
    private var page by mutableStateOf<TestPage?>(null)
    private var testBuild by mutableStateOf(true)

    private fun keptOffNow(page: TestPage?, testBuild: Boolean): Boolean {
        compose.runOnIdle { this.page = page; this.testBuild = testBuild }
        compose.waitForIdle()
        return (view!!.context as Activity).window.attributes.flags and WindowManager.LayoutParams.FLAG_SECURE != 0
    }

    @Test
    fun exactlyFourPagesAndOnlyInATestBuild() {
        assertEquals(listOf("DRAW_FENCE", "SITE_ZONES", "SITE_SETUP", "ADMIN_CONSOLE"), TestPage.entries.map { it.name })
        compose.setContent {
            view = LocalView.current
            KeepOffScreenshots(page, testBuild)
        }
        for (each in TestPage.entries) {
            assertTrue("$each in a real build", keptOffNow(each, testBuild = false))
            assertEquals("$each in a test build", false, keptOffNow(each, testBuild = true))
            // Every other page in a test build, opened from one of the four: kept off again.
            assertTrue("another page after $each", keptOffNow(null, testBuild = true))
        }
        assertTrue("another page in a real build", keptOffNow(null, testBuild = false))
    }
}
