package com.example.erp.app

import android.content.Context
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.v2.createEmptyComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performScrollTo
import com.example.erp.core.KeyScope
import com.example.erp.core.SignInConfig
import com.example.erp.core.SignupRecord
import com.example.erp.core.SignupState
import com.example.erp.core.Tracer
import java.io.File
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.android.controller.ActivityController
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** P323: what the app's own screen DRAWS after a sign-out in a build that can sign up, where "Request access" is in front. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class SignOutPageTest {
    @get:Rule val compose = createEmptyComposeRule()
    private val app get() = RuntimeEnvironment.getApplication()
    private val oneAccount = Account::class.java.getDeclaredField("one").apply { isAccessible = true }
    private val oneDesk = SignupDesk::class.java.getDeclaredField("one").apply { isAccessible = true }
    private val before = oneAccount.get(null) to oneDesk.get(null)
    private lateinit var account: Account
    private val freeBefore = Account.freeBytes
    private var screen: ActivityController<MainActivity>? = null

    @Before
    fun aPhoneThatCanSignUp() {
        // Made-up sign-in values, never the build's own: a build without any is a stand-in, whose page is "Make your key".
        val base = "https:" + "//erp.example.invalid" // in two parts: no address in the source
        account = Account(app, SignInConfig(base, "client-1", "erp.example.invalid", "/signed-in"), "0.1.0", PhoneLock(app), Tracer())
        oneAccount.set(null, account)
        val desk = SignupDesk(app, account, HttpTransport(base, "0.1.0", base), KeyScope.of("example.invalid")!!, base to base, "erp.example.invalid", main = { it() }, worker = { it() })
        assertTrue(desk.ready)
        oneDesk.set(null, desk)
    }

    @After
    fun restore() {
        screen?.pause()?.stop()?.destroy()
        Account.wipeStepFault = {}
        Account.afterWipeStep = {}
        Account.noteWritten = { _, run -> run() }
        Account.freeBytes = freeBefore
        Account.noteStuck = false
        app.getSharedPreferences(Account.WIPING, Context.MODE_PRIVATE).edit().clear().commit()
        SignupStore.forget(app)
        oneAccount.set(null, before.first)
        oneDesk.set(null, before.second)
    }

    private fun open() {
        screen = Robolectric.buildActivity(MainActivity::class.java).setup()
        compose.waitForIdle()
    }

    private fun drawn(text: String) = compose.onNodeWithText(text).performScrollTo().assertIsDisplayed()
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text).fetchSemanticsNodes().size)

    @Test
    fun aFinishedSignOutIsSaidOnRequestAccess() {
        account.signOut(null)
        open()
        drawn(REQUEST)
        drawn(Account.SIGNED_OUT)
        absent(Account.SIGNOUT_UNFINISHED)
    }

    /** P349: the own face's days are looked at when the app comes to the front, with nobody signed in and nothing unlocked. */
    @Test
    fun p349_theOwnFaceIsLookedAtWheneverTheAppComesToTheFront() {
        account.signOut(null)
        open()
        val face = File(app.noBackupFilesDir, "own-face/own.sealed")
        // A copy without its times is one that goes at once, whatever the clock says.
        fun left() { face.parentFile!!.mkdirs(); face.writeText("x") }
        // The folder too: the app deletes it just after the file, and a copy written in between would lose its folder.
        fun gone() { val end = System.currentTimeMillis() + 5_000; while (face.parentFile!!.exists() && System.currentTimeMillis() < end) Thread.sleep(10); assertFalse(face.parentFile!!.exists()) }
        left()
        screen!!.pause().resume()
        gone()
        // Not while a sign-out's wipe is due: that deletes everything itself.
        left()
        app.getSharedPreferences(Account.WIPING, Context.MODE_PRIVATE).edit().putBoolean(Account.WIPE_STARTED, true).commit()
        screen!!.pause().resume()
        Thread.sleep(300)
        assertTrue(face.exists())
        face.parentFile!!.deleteRecursively()
    }

    /** And the page stops saying it as soon as a later try in the same run finishes the wipe. */
    @Test
    fun anUnfinishedSignOutIsSaidOnRequestAccessUntilItIsFinished() {
        Account.wipeStepFault = { if (it == 3) error("still broken") }
        account.signOut(null)
        open()
        drawn(REQUEST)
        drawn(Account.SIGNOUT_UNFINISHED)
        absent(Account.SIGNED_OUT)
        assertTrue("still held", account.wipeHolds())
        Account.wipeStepFault = {}
        assertFalse("finished on this try", account.wipeHolds())
        compose.waitForIdle()
        drawn(Account.SIGNED_OUT)
        absent(Account.SIGNOUT_UNFINISHED)
    }

    /** The earlier person's request could not be cleared: it is not shown, "Request access" says "not finished". */
    @Test
    fun aRequestLeftBehindIsNotShownAfterAnUnfinishedSignOut() {
        val request = SignupRecord("S".repeat(40) + "abcdefgh", "042517", SignupState.REFUSED, java.time.Instant.parse("2026-12-05T10:00:00Z"))
        SignupStore(app).keep(request)
        Account.wipeStepFault = { if (it == 6) error("still broken") }
        account.signOut(null)
        assertEquals("the record stayed", request, SignupStore(app).record)
        open()
        absent("Request closed") // the request's own page
        drawn(REQUEST)
        drawn(Account.SIGNOUT_UNFINISHED)
    }

    /** The sign-up's word of a key could not be cleared: the sign-in page is in front and says "not finished" too. */
    @Test
    fun anUnfinishedSignOutIsSaidAlsoOverAKeyLeftBehind() {
        SignupStore(app).run { making("a@example.com", byteArrayOf(1, 2, 3)); taken() }
        Account.wipeStepFault = { if (it == 1 || it == 6) error("still broken") } // both steps that clear it
        account.signOut(null)
        assertTrue("the key's record stayed", SignupStore(app).enrolled)
        open()
        absent(REQUEST)
        drawn(Account.SIGNOUT_UNFINISHED)
    }

    /** P73: an alert tapped and waiting for the unlock is never followed for the next person; for the same one it waits on. */
    @Test
    fun aTappedAlertGoesWithItsPerson() {
        val wish = listOf("getGoTo", "getGoTool", "getGoItem").map { MainActivity::class.java.getDeclaredMethod(it).apply { isAccessible = true } }
        fun kept() = wish.map { it.invoke(screen!!.get()) }
        app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit().putString("user", "a@example.com").commit()
        assertEquals("a@example.com", account.user)
        screen = Robolectric.buildActivity(MainActivity::class.java, AlertCenter.openApp(app, com.example.erp.core.Slot.MESSAGE, "!room:chat.example.com")).setup()
        compose.waitForIdle()
        val tapped = listOf(Place.CHAT, null, InboxJump("!room:chat.example.com"))
        assertEquals(tapped, kept())
        account.onChange() // anything about the same person: the door is Out here too, before the unlock
        compose.waitForIdle()
        assertEquals("still waiting for the unlock", tapped, kept())
        account.signOut(null)
        compose.waitForIdle()
        assertEquals(listOf(null, null, null), kept())
        // Signed in meanwhile as someone else, without this screen hearing of the sign-out between.
        screen!!.newIntent(AlertCenter.openApp(app, com.example.erp.core.Slot.MESSAGE, "!room:chat.example.com"))
        assertEquals(tapped, kept())
        app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit().putString("user", "b@example.com").commit()
        account.onChange()
        compose.waitForIdle()
        assertEquals(listOf(null, null, null), kept())
    }

    /** P382: "Open" on the banner of the phone's own test opens the app and takes the test's two entries away, never a real approval's. */
    @Test
    fun p382_openOnTheTestsBannerClearsOnlyTheTest() {
        Session.lock()
        open()
        org.robolectric.Shadows.shadowOf(app).grantPermissions(android.Manifest.permission.POST_NOTIFICATIONS)
        AlertCenter.prepare(app)
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().putString("wrapped", "x").commit()
        AlertCenter.clear(app)
        try {
            AlertCenter.receive(app, mapOf("kind" to "test"))
            AlertCenter.receive(app, mapOf("v" to "2", "kind" to "approval", "needs" to "decide", "mark" to STAND_IN_PAYMENT, "about" to "payment"))
            val list = org.robolectric.Shadows.shadowOf(app.getSystemService(android.app.NotificationManager::class.java))
            fun shown() = list.activeNotifications.map { it.id }.toSet()
            val real = setOf(com.example.erp.core.Slot.DECIDE.id, 100 + com.example.erp.core.Slot.DECIDE.id)
            assertEquals(real + setOf(AlertCenter.TEST_ENTRY_ID, AlertCenter.TEST_RING_ID), shown())
            fun openOn(id: Int) = list.activeNotifications.single { it.id == id }.notification.actions.single { it.title == "Open" }.actionIntent
            screen!!.newIntent(org.robolectric.Shadows.shadowOf(openOn(AlertCenter.TEST_RING_ID)).savedIntent)
            assertEquals("the real one stays, in the list and ringing", real, shown())
            assertEquals("it still leads to Inbox", Place.INBOX, MainActivity::class.java.getDeclaredMethod("getGoTo").apply { isAccessible = true }.invoke(screen!!.get()))
        } finally {
            AlertCenter.clear(app)
            app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().clear().commit()
        }
    }

    /** P73: two taps before the unlock: the second alone counts, its missing item too. */
    @Test
    fun aSecondTappedAlertTakesNothingFromTheFirst() {
        val wish = listOf("getGoTo", "getGoTool", "getGoItem").map { MainActivity::class.java.getDeclaredMethod(it).apply { isAccessible = true } }
        val room = AlertCenter.openApp(app, com.example.erp.core.Slot.MESSAGE, "!room:chat.example.com")
        screen = Robolectric.buildActivity(MainActivity::class.java, room).setup()
        for ((slot, place) in listOf(com.example.erp.core.Slot.DECIDE to Place.INBOX, com.example.erp.core.Slot.MESSAGE to Place.CHAT)) {
            screen!!.newIntent(room)
            assertEquals(InboxJump("!room:chat.example.com"), wish[2].invoke(screen!!.get()))
            screen!!.newIntent(AlertCenter.openApp(app, slot))
            assertEquals(listOf(place, null, null), wish.map { it.invoke(screen!!.get()) })
        }
    }

    /** P73 (C21): the network is back: chat's pusher gets a new round, with the wait and the spread of what waits to be sent. */
    @Test
    fun theNetworkBackStartsChatsRegistrationAgain() {
        val asked = java.util.concurrent.CopyOnWriteArrayList<String?>()
        open()
        ChatStore.alertsAt("address-1")
        ChatStore.hold(object : ChatClient {
            override fun spaces() = emptyList<com.example.erp.core.Space>()
            override fun actions(sign: (String, (Boolean, String?) -> Unit) -> Unit) = error("not used")
            override fun pusher(address: String?) = asked.add(address)
            override fun close(): kotlinx.coroutines.Job = kotlinx.coroutines.Job().apply { complete() }
        })
        try {
            assertEquals(listOf<String?>("address-1"), asked.toList())
            val network = org.robolectric.shadows.ShadowNetwork.newInstance(1)
            org.robolectric.Shadows.shadowOf(app.getSystemService(android.net.ConnectivityManager::class.java)).networkCallbacks.forEach { it.onAvailable(network) }
            org.robolectric.Shadows.shadowOf(android.os.Looper.getMainLooper()).idleFor(java.time.Duration.ofSeconds(63))
            compose.waitUntil(5_000) { asked.size == 2 }
        } finally {
            ChatStore.close()
        }
    }

    /**
     * The storage is full and refuses the note: the page says to free space and come back, not to close the app, also after
     * a tap whose try found the sign-out unfinished. Space freed, coming back finishes the sign-out and the page says so.
     */
    @Test
    fun aFullStorageAsksForSpaceAndComingBackFinishesTheSignOut() {
        Account.freeBytes = { Account.FULL_BYTES - 1 }
        Account.noteWritten = { writing, run -> if (writing) false else run() }
        account.signOut(null)
        open()
        SignupDesk.of(app, account).trouble = Account.SIGNOUT_UNFINISHED // what such a tap leaves (SignUpTest)
        assertTrue("still held", account.wipeHolds())
        compose.waitForIdle()
        drawn(Account.SIGNOUT_STORAGE_FULL)
        absent(Account.SIGNOUT_UNFINISHED)
        screen!!.pause().stop()
        Account.freeBytes = { Account.FULL_BYTES }
        Account.noteWritten = { _, run -> run() }
        screen!!.restart().start().resume()
        compose.waitUntil(20_000) { !Account.wipeDue(app) && account.door == com.example.erp.core.Door.Out(Account.SIGNED_OUT) }
        compose.waitForIdle()
        drawn(Account.SIGNED_OUT)
        absent(Account.SIGNOUT_STORAGE_FULL)
        absent(Account.SIGNOUT_UNFINISHED)
    }

    /** A full storage alone is not enough: the note is written, so closing and opening the app does finish it. */
    @Test
    fun aFullStorageThatTookTheNoteSaysTheOrdinarySentence() {
        Account.freeBytes = { 0 }
        Account.wipeStepFault = { if (it == 3) error("still broken") }
        account.signOut(null)
        open()
        drawn(Account.SIGNOUT_UNFINISHED)
        absent(Account.SIGNOUT_STORAGE_FULL)
    }

    /** The storage refuses the note: only this run knows of the wipe. Freed meanwhile, coming back to the app finishes it. */
    @Test
    fun aRefusedNoteIsTriedAgainWhenTheAppComesBackToTheFront() {
        val runs = java.util.concurrent.CopyOnWriteArrayList<Thread>()
        Account.freeBytes = { Account.FULL_BYTES } // refused for another reason than a full storage
        Account.noteWritten = { writing, run -> if (writing) false else run() }
        account.signOut(null)
        assertTrue(Account.noteStuck)
        Account.afterWipeStep = { if (it == 0) runs += Thread.currentThread() }
        open()
        compose.waitUntil(20_000) { runs.size == 1 }
        assertTrue("still refused, still held", account.wipeHolds()) // waits for the run above
        drawn(Account.SIGNOUT_UNFINISHED)
        absent(Account.SIGNOUT_STORAGE_FULL)
        screen!!.pause().stop()
        Account.noteWritten = { _, run -> run() }
        runs.clear()
        screen!!.restart().start().resume()
        compose.waitUntil(20_000) { !Account.wipeDue(app) && account.door == com.example.erp.core.Door.Out(Account.SIGNED_OUT) }
        compose.waitForIdle()
        drawn(Account.SIGNED_OUT)
        assertEquals(1, runs.size)
        assertFalse("off the main thread", runs.single() === android.os.Looper.getMainLooper().thread)
    }

    /** With the note on the storage the next start does it (and is counted): coming back runs nothing. */
    @Test
    fun aNotedWipeWaitsForTheNextStart() {
        Account.wipeStepFault = { if (it == 3) error("still broken") }
        account.signOut(null)
        assertFalse(Account.noteStuck)
        var ran = 0
        Account.afterWipeStep = { ran++ }
        open()
        screen!!.pause().stop().restart().start().resume()
        Thread.sleep(300) // a run off the main thread would have begun
        compose.waitForIdle()
        assertEquals(0, ran)
    }

    private companion object {
        const val REQUEST = "Your phone becomes your key." // the lead of "Request access"
    }
}
