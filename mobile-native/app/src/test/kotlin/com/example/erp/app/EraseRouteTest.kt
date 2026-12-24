package com.example.erp.app

import android.content.ComponentName
import android.content.Context
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.assertHasClickAction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.junit4.v2.createEmptyComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import com.example.erp.core.SignInConfig
import com.example.erp.core.Tracer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** P323: the erase page comes in place of the app, only while a wipe is due and three starts did not finish it, and needs no account. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class EraseRouteTest {
    @get:Rule val compose = createEmptyComposeRule()
    private val app get() = RuntimeEnvironment.getApplication()
    private fun note(due: Boolean) = app.getSharedPreferences(Account.WIPING, Context.MODE_PRIVATE).edit().clear().putBoolean(Account.WIPE_STARTED, due).commit()

    private val oneAccount = Account::class.java.getDeclaredField("one").apply { isAccessible = true }
    private val oneBefore = oneAccount.get(null)
    private val oneDesk = SignupDesk::class.java.getDeclaredField("one").apply { isAccessible = true }
    private val deskBefore = oneDesk.get(null)
    private val eraserBefore = Account.eraser

    @After
    fun restore() {
        oneAccount.set(null, oneBefore)
        oneDesk.set(null, deskBefore)
        app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit().clear().commit()
        Account.wipeStepFault = {}
        Account.eraseReady = false
        Account.eraser = eraserBefore
        note(false)
        Session.lock()
    }

    private fun named() = listOf(NAME, "a@example.com").sumOf { compose.onAllNodesWithText(it, substring = true).fetchSemanticsNodes().size }
    private fun pages() = compose.onAllNodesWithText(EraseWords.LEAD).fetchSemanticsNodes().size

    private fun main() = Robolectric.buildActivity(MainActivity::class.java)

    /** The account's own file cannot be cleared either (step 19, the last), so the earlier person's name is still on the phone. */
    @Before
    fun stuck() {
        app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit().putString("user", "a@example.com").putString("name", NAME).commit()
        Account.wipeStepFault = { if (it == 3 || it == 19) error("still broken") }
        note(true)
    }

    @Test
    fun beforeTheThirdFailedStartTheAppsOwnScreenComes() {
        // Made-up sign-in values, never the build's own (a build without any shows "Make your key"), and a desk that cannot
        // sign up, so the sign-in page is in front: the one that names the person.
        val account = Account(app, SignInConfig("https:" + "//erp.example.invalid", "client-1", "erp.example.invalid", "/signed-in"), "0.1.0", PhoneLock(app), Tracer())
        oneAccount.set(null, account)
        oneDesk.set(null, SignupDesk(app, account, null, null, null, "erp.example.invalid", main = { it() }, worker = { it() }))
        val screen = main().setup()
        compose.waitForIdle()
        assertFalse(screen.get().isFinishing)
        assertEquals(0, pages())
        assertEquals("this page names the person, so the look at the erase page can fail", 1, named())
        screen.pause().stop().destroy()
    }

    /** A wipe that hangs holds the account: neither the app's screen nor the erase page may ask for it. */
    @Test
    fun onceOfferedTheAppsScreenSendsOnToTheErasePageWithoutTheAccount() {
        oneAccount.set(null, null)
        Account.eraseReady = true
        val screen = main().create()
        assertTrue(screen.get().isFinishing)
        assertEquals(EraseActivity::class.java.name, Shadows.shadowOf(screen.get()).nextStartedActivity.component?.className)
        screen.destroy()
        val page = Robolectric.buildActivity(EraseActivity::class.java).setup()
        compose.waitForIdle()
        fun shown() {
            compose.onNodeWithText(EraseWords.LEAD).assertIsDisplayed()
            assertEquals("nothing of the earlier person", 0, named())
            compose.onAllNodes(hasClickAction()).assertCountEquals(1) // the one button, nothing else to tap
            compose.onNodeWithText(EraseWords.BUTTON).assertHasClickAction()
        }
        shown()
        page.recreate()
        compose.waitForIdle()
        shown()
        assertNull("the account was never asked for", oneAccount.get(null))
        // The wipe finished after all: the app opens.
        note(false)
        Account.eraseReady = false
        compose.waitForIdle()
        assertTrue(page.get().isFinishing)
        assertEquals(MainActivity::class.java.name, Shadows.shadowOf(page.get()).nextStartedActivity.component?.className)
        page.pause().stop().destroy()
    }

    /** Neither the page nor its question takes a tap that comes through another app's window. */
    @Test
    fun thePageAndItsQuestionTakeNoTapThroughAnotherWindow() {
        Account.eraseReady = true
        val page = Robolectric.buildActivity(EraseActivity::class.java).setup()
        compose.waitForIdle()
        assertTrue("the page", page.get().window.decorView.filterTouchesWhenObscured)
        compose.onNodeWithText(EraseWords.BUTTON).performClick()
        compose.waitForIdle()
        compose.onNodeWithText(EraseWords.QUESTION).assertIsDisplayed()
        assertTrue("the question", org.robolectric.shadows.ShadowDialog.getLatestDialog().window!!.decorView.filterTouchesWhenObscured)
        page.pause().stop().destroy()
    }

    /** The wipe finishes while the question is open: "Erase" erases nothing and shows no failure; the app opens. */
    @Test
    fun aWipeThatFinishesAsEraseIsTappedIsNoRefusal() {
        var asked = 0
        Account.eraser = { asked++; false }
        fun refusals() = compose.onAllNodesWithText(EraseWords.REFUSED).fetchSemanticsNodes().size
        Account.eraseReady = true
        val page = Robolectric.buildActivity(EraseActivity::class.java).setup()
        compose.waitForIdle()
        compose.onNodeWithText(EraseWords.BUTTON).performClick()
        compose.waitForIdle()
        note(false) // the wipe's last write; the flag follows it a moment later
        compose.onNodeWithText(EraseWords.YES).performClick()
        compose.waitForIdle()
        assertEquals("Android was not asked", 0, asked)
        assertEquals("no failure text", 0, refusals())
        Account.eraseReady = false
        compose.waitForIdle()
        assertTrue("the app opens", page.get().isFinishing)
        page.pause().stop().destroy()
        // Still due: a refusal by the phone is said, as before.
        note(true)
        Account.eraseReady = true
        val again = Robolectric.buildActivity(EraseActivity::class.java).setup()
        compose.waitForIdle()
        compose.onNodeWithText(EraseWords.BUTTON).performClick()
        compose.waitForIdle()
        compose.onNodeWithText(EraseWords.YES).performClick()
        compose.waitForIdle()
        assertEquals(1, asked)
        assertEquals(1, refusals())
        again.pause().stop().destroy()
    }

    /** No wipe due: the flag alone opens nothing, and no other app can open the page. */
    @Test
    fun theErasePageIsNotOpenToOthersAndNeedsADueWipe() {
        assertFalse(app.packageManager.getActivityInfo(ComponentName(app, EraseActivity::class.java), 0).exported)
        note(false)
        Account.eraseReady = true
        val page = Robolectric.buildActivity(EraseActivity::class.java).setup()
        compose.waitForIdle()
        assertEquals(0, pages())
        assertTrue(page.get().isFinishing)
        page.pause().stop().destroy()
    }

    private companion object {
        const val NAME = "Sample Person"
    }
}
