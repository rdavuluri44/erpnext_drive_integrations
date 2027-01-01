package com.example.erp.app

import android.content.Context
import android.os.Looper
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createEmptyComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import com.example.erp.core.Door
import com.example.erp.core.KeyScope
import com.example.erp.core.Reply
import com.example.erp.core.SignInConfig
import com.example.erp.core.SignedIn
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
import org.robolectric.Shadows.shadowOf
import org.robolectric.android.controller.ActivityController
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * P331 (the owner's review of 259da64e4): the app's own screen while a sign-out runs, on Android 10, where Back ends the
 * root screen and opening the app again makes a new one. The middle of the wipe is played: the lock's key has left the
 * phone's key store ([PlayedKeyStore], empty), its file is still there.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [29])
class SigningOutTest {
    @get:Rule val compose = createEmptyComposeRule()
    private val app get() = RuntimeEnvironment.getApplication()
    private val oneAccount = Account::class.java.getDeclaredField("one").apply { isAccessible = true }
    private val oneDesk = SignupDesk::class.java.getDeclaredField("one").apply { isAccessible = true }
    private val before = oneAccount.get(null) to oneDesk.get(null)
    private val base = "https:" + "//erp.example.invalid" // in two parts: no address in the source
    private val lockFile get() = app.getSharedPreferences("lock", Context.MODE_PRIVATE)
    private lateinit var account: Account
    private val screens = mutableListOf<ActivityController<MainActivity>>()

    @Before
    fun aPhoneWithAKey() {
        Account.reportsContact = "" // no reports' notice but where a test asks for it
        newProcess()
        oneDesk.set(null, SignupDesk(app, account, HttpTransport(base, "0.1.0", base), KeyScope.of("example.invalid")!!, base to base, "erp.example.invalid", main = { it() }, worker = { it() }))
        Session.askOnArrival = false
        lockFile.edit().putString(PhoneLock.WRAPPED, "a-locked-data-key").commit()
    }

    /** The app's one account, made anew from what the phone holds, as each start of its process does. */
    private fun newProcess() {
        account = Account(app, SignInConfig(base, "client-1", "erp.example.invalid", "/signed-in"), "0.1.0", PhoneLock(app), Tracer())
        oneAccount.set(null, account)
    }

    @After
    fun restore() {
        Account.reportsContact = BuildConfig.REPORTS_CONTACT
        PlayedKeyStore.keys.clear()
        Session.lock()
        screens.forEach { runCatching { it.pause().stop().destroy() } }
        Session.back() // its "left at" is of this test's clock: the next test starts earlier and would be locked
        java.security.Security.removeProvider("AndroidKeyStore")
        lockFile.edit().clear().commit()
        oneAccount.set(null, before.first)
        oneDesk.set(null, before.second)
        Session.askOnArrival = true
        Recover.reset()
    }

    private fun screen(): ActivityController<MainActivity> = Robolectric.buildActivity(MainActivity::class.java).setup().also {
        screens += it
        compose.waitForIdle()
    }

    private fun signingOutDrawn() = compose.onAllNodesWithText("Signing you out\u2026").fetchSemanticsNodes().size == 1

    @Test
    fun everyScreenShowsTheSignOutAndNoneReadsTheLockInTheMiddleOfTheWipe() {
        PlayedKeyStore.install()
        assertTrue(account.beginSignOut())
        val first = screen()
        assertTrue("the first screen", signingOutDrawn())
        first.pause().stop().destroy()
        screens.clear()
        screen()
        assertTrue("a new screen, opened meanwhile", signingOutDrawn())
        assertNull("not read as a key the phone removed", PhoneLock(app).loss)
        assertTrue("the lock's file is left to the wipe", lockFile.contains(PhoneLock.WRAPPED))
        // The wipe ends: this screen, not the one the person tapped in, goes on and reads the lock.
        account.signOut(null)
        account.signOutEnded()
        shadowOf(Looper.getMainLooper()).idle()
        compose.waitForIdle()
        assertFalse(signingOutDrawn())
        assertNull(PhoneLock(app).loss)
        assertTrue("the page after a sign-out", compose.onAllNodesWithText(REQUEST).fetchSemanticsNodes().isNotEmpty())
    }

    @Test
    fun backDoesNothingWhileTheSignOutRuns() {
        assertTrue(account.beginSignOut())
        val activity = screen().get()
        activity.onBackPressedDispatcher.onBackPressed()
        compose.waitForIdle()
        assertFalse("Back ended the screen", activity.isFinishing)
        assertTrue(signingOutDrawn())
    }

    @Test
    fun comingBackToTheScreenAsksForNoFingerprintWhileTheSignOutRuns() {
        val screen = screen()
        assertTrue(account.beginSignOut())
        screen.pause()
        Session.lock() // the wipe's own step: the next arrival would ask by itself
        screen.resume()
        assertTrue("nothing was asked", Session.askOnArrival)
        assertEquals("the lock's file is left to the wipe", true, lockFile.contains(PhoneLock.WRAPPED))
    }

    /** The review of 53682cd03: the reports' notice, its OK and the next start of the app, on the app's real screen. */
    @Test
    fun theReportsNoticeIsReadOnceAndNotShownAtTheNextStart() {
        PlayedKeyStore.install()
        PlayedKeyStore.keys["app-lock"] = javax.crypto.spec.SecretKeySpec(ByteArray(32) { 9 }, "AES")
        Account.reportsContact = "A Person, 00000 00000"
        val title = "This is a test app"
        val shown = { compose.onAllNodesWithText(title).fetchSemanticsNodes().size to compose.onAllNodesWithText("More").fetchSemanticsNodes().isNotEmpty() }
        val signedIn = {
            Account::class.java.getDeclaredMethod("show", Door::class.java).apply { isAccessible = true }
                .invoke(account, Door.In(SignedIn("a@example.com", "Person A", false, emptyList(), emptyList())))
        }
        signedIn()
        val first = screen()
        assertEquals("locked: the lock first, no notice yet", 0, shown().first)
        Session.open(ByteArray(32) { 7 })
        compose.waitForIdle()
        assertEquals("the notice, not the app's screens", 1 to false, shown())
        compose.onNodeWithText("OK").performScrollTo().performClick()
        compose.waitForIdle()
        assertEquals("the app's screens", 0 to true, shown())
        first.pause().stop().destroy()
        screens.clear()
        newProcess()
        signedIn()
        screen()
        assertEquals("the next start: no notice", 0 to true, shown())
    }

    /** What the pretend server says to a `bootstrap`; every other call finds no connection. */
    @Volatile private var says: Reply = Reply.NoConnection("no signal")

    /** How far the account's clocks run ahead of the phone's. */
    private var ahead = 0L

    private fun answer(vararg more: Pair<String, String>) = Reply.Answer(200, fields = mapOf("user" to "a@example.com", "full_name" to "Person A", "manager" to "true", "has_mailbox" to "true",
        "chat_name" to "@a:chat.example.com", "sites" to "[]", "check_in_sites" to "[]", "contract" to com.example.erp.core.SignIn.KNOWN_CONTRACTS.first(), "minimum_app_version" to "0.0.0") + more)

    /** Signed in and open through the app's own way, on an [Account] with this test's server and clocks. */
    private fun signInAndOpen(first: Reply = answer()) {
        PlayedKeyStore.install()
        PlayedKeyStore.keys["app-lock"] = javax.crypto.spec.SecretKeySpec(ByteArray(32) { 9 }, "AES")
        val config = SignInConfig(base, "client-1", "erp.example.invalid", "/signed-in")
        account = Account(app, config, "0.1.0", PhoneLock(app), Tracer(), wall = { System.currentTimeMillis() + ahead }, running = { android.os.SystemClock.elapsedRealtime() + ahead }, boot = { 1 }, transport = { server, version ->
            object : HttpTransport(server, version, server) {
                override fun form(method: String, fields: String, trackingId: String, bearer: String?, streamed: Boolean): Reply =
                    Reply.Answer(200, fields = mapOf("access_token" to "access-1", "refresh_token" to "refresh-1", "token_type" to "Bearer", "expires_in" to "360000"))

                override fun callAs(bearer: String?, method: String, args: Map<String, String?>, trackingId: String, read: Boolean, start: Boolean, go: () -> Boolean): Reply =
                    if (method == com.example.erp.core.SignIn.BOOTSTRAP) says else Reply.NoConnection("no signal")
            }
        })
        oneAccount.set(null, account)
        oneDesk.set(null, SignupDesk(app, account, HttpTransport(base, "0.1.0", base), KeyScope.of("example.invalid")!!, base to base, "erp.example.invalid", main = { it() }, worker = { it() }))
        says = first
        Session.open(ByteArray(32) { 7 })
        val state = account.begin()!!.substringAfter("&state=").substringBefore("&")
        account.returned(config.returnAddress + "?code=code-1&state=" + state)
        assertTrue(account.opened())
        assertTrue("${account.door}", account.door is Door.In)
    }

    private fun shows(text: String) = compose.onAllNodes(hasText(text, substring = true)).fetchSemanticsNodes().isNotEmpty()

    /**
     * The start answers the open app asks for by itself ([Account.start]), while a form is open: a good one, and none past the
     * offline hours, leave the form and what is typed alone; a refusal and "update the app" close it at once, and what was
     * typed and not kept yet is gone.
     */
    @Test
    fun startAnswersWhileAFormIsOpen() {
        fun asked(reply: Reply) {
            says = reply
            account.start(byItself = true)
            shadowOf(Looper.getMainLooper()).idle()
            compose.waitForIdle()
        }
        val field = hasSetTextAction() and hasText("User ID of the person")
        fun form() {
            compose.onNodeWithText("More").performClick()
            compose.onNodeWithText(Tool.SESSIONS.title).performScrollTo().performClick()
            compose.waitUntil(5_000) { compose.onAllNodes(field).fetchSemanticsNodes().size == 1 }
        }
        signInAndOpen()
        screen()
        form()
        compose.onNode(field).performScrollTo().performTextInput("typed-and-not-kept")
        asked(answer())
        assertTrue("a good answer: still there", shows("typed-and-not-kept"))
        ahead = 13 * 3_600_000L
        assertTrue(account.copiesHidden())
        asked(Reply.NoConnection("no signal"))
        assertTrue("no answer past the offline hours: still there", shows("typed-and-not-kept"))
        for ((closes, says) in listOf(
            Reply.Answer(403, "No access.", mapOf("code" to "no_access")) to com.example.erp.core.SignInFailure.NOT_ALLOWED.sentence,
            answer("minimum_app_version" to "0.2.0") to "the new one is not ready yet",
            // P384: with a release the app can check, its own update.
            answer("minimum_app_version" to "0.2.0", "latest_app_version" to "0.2.0", "latest_app_sha256" to "a".repeat(64)) to "Update it to go on.",
        )) {
            asked(closes)
            assertFalse("$says: the form is closed", shows("typed-and-not-kept"))
            assertTrue("$says: its page is in front", shows(says))
            asked(answer())
            assertFalse("$says: what was typed is gone", shows("typed-and-not-kept"))
            form()
            assertFalse(shows("typed-and-not-kept"))
            compose.onNode(field).performScrollTo().performTextInput("typed-and-not-kept")
            assertTrue(shows("typed-and-not-kept"))
        }
    }

    /**
     * [place] hidden by the offline limit opens with the open app's own answer, not at its next look: no recovery pass runs in
     * this test and its own minute is far, so only the answer's word to the page can open it.
     */
    private fun hiddenPageOpensWithTheAnswer(hidden: String, opens: String, place: () -> Unit) {
        signInAndOpen()
        val made = Robolectric.buildActivity(MainActivity::class.java)
        fun put(name: String, value: Any) = MainActivity::class.java.getDeclaredField("$name\$delegate").apply { isAccessible = true }.set(made.get(), lazyOf(value))
        put("chatLink", ChatLink(app, com.example.erp.core.ChatSignInConfig("https:" + "//sso.example.com", "chat-app-client", "https:" + "//app.example.com/chat-signed-in"), who = { null }, connect = { error("no chat client here") }, abis = listOf("arm64-v8a")))
        put("mail", MailLink(app, com.example.erp.core.MailSignInConfig("https:" + "//sso.example.com", "office-mail", "app.example.com", "/mail-signed-in", "https:" + "//mail.example.com/.well-known/jmap"), HttpTransport(base, "0.1.0", base), android.os.SystemClock::elapsedRealtime, { "a@example.com" }))
        screens += made.setup()
        compose.waitForIdle()
        place()
        compose.waitUntil(5_000) { shows(opens) }
        ahead = 13 * 3_600_000L
        compose.mainClock.advanceTimeBy(61_000) // the page's own minute
        compose.waitUntil(5_000) { shows(hidden) }
        val before = compose.mainClock.currentTime
        Recover.reset()
        Recover.known(true)
        MainActivity::class.java.getDeclaredMethod("askStart", Boolean::class.java).apply { isAccessible = true }.invoke(made.get(), true)
        compose.waitUntil(5_000) { shadowOf(Looper.getMainLooper()).idle(); shows(opens) }
        assertFalse(account.copiesHidden())
        assertTrue("not its own minute", compose.mainClock.currentTime - before < 30_000)
    }

    /** The owner and the MD, 24 Dec 2026: Chat opens at once with the answer. */
    @Test
    fun chatHiddenByTheLimitOpensWithTheOpenAppsOwnAnswer() = hiddenPageOpensWithTheAnswer(com.example.erp.core.ChatGate.OFFLINE_TOO_LONG.sentence!!, SIGN_IN_TO_CHAT) {
        compose.onAllNodes(hasText("Chat") and hasClickAction())[0].performClick()
    }

    /** The owner and the MD, 24 Dec 2026: Mail opens at once with the answer. */
    @Test
    fun mailHiddenByTheLimitOpensWithTheOpenAppsOwnAnswer() = hiddenPageOpensWithTheAnswer(com.example.erp.core.MailGate.OFFLINE_TOO_LONG.sentence!!, SIGN_IN_TO_MAIL) {
        compose.onNodeWithText("More").performClick()
        compose.onAllNodes(hasText(Tool.MAIL.title) and hasClickAction())[0].performScrollTo().performClick()
    }

    /**
     * P382, the app's own wiring on Android 15, signed in through the app's own way: the page, the phone's question, then
     * the battery line, Cockpit's line, one more question by the button, then the phone's setting; repaired, it goes.
     */
    @Test
    @Config(sdk = [35])
    fun p382_theAppAsksForAlertsAndSaysWhileTheyAreOff() {
        val alerts = android.Manifest.permission.POST_NOTIFICATIONS
        shadowOf(app).denyPermissions(alerts)
        Session.back() // a "left at" of another class's clock would lock the app at its start
        signInAndOpen()
        val screen = screen()
        val activity = screen.get()
        fun asked() = shadowOf(activity).lastRequestedPermission
        fun answer(result: Int?) {
            @Suppress("DEPRECATION")
            activity.onRequestPermissionsResult(asked().requestCode, arrayOf(alerts), if (result == null) IntArray(0) else intArrayOf(result))
            compose.waitForIdle()
        }
        fun tap(label: String) = compose.onNode(hasText(label) and hasClickAction()).performScrollTo().performClick()
        assertTrue(shows(ALERT_PAGE_WHY))
        assertNull(asked())
        tap("Allow alerts")
        val first = asked()
        assertEquals(listOf(alerts), first.requestedPermissions.toList())
        assertFalse("the phone's question is in front", shows(com.example.erp.core.BATTERY_ASK))
        answer(null) // dismissed
        assertFalse(shows(ALERT_PAGE_WHY))
        assertTrue("then the battery", shows(com.example.erp.core.BATTERY_ASK))
        compose.onNodeWithText("OK").performClick()
        screen.pause().resume()
        compose.waitUntil(10_000) { shows(ALERTS_OFF) }
        assertFalse(shows(ALERTS_OFF_PAGE))
        tap("Allow alerts")
        assertFalse("asked one more time", first === asked())
        answer(android.content.pm.PackageManager.PERMISSION_DENIED)
        compose.waitUntil(10_000) { shows(ALERTS_OFF_PAGE) }
        tap("Open the phone's setting")
        assertEquals(android.provider.Settings.ACTION_APP_NOTIFICATION_SETTINGS, shadowOf(activity).nextStartedActivity.action) // the newest
        shadowOf(app).grantPermissions(alerts)
        screen.pause().stop().start().resume()
        compose.waitUntil(10_000) { !shows(ALERTS_OFF) }
    }

    /**
     * P383, the app's own wiring: the name the server told at the sign-in stands on "Sign in on a computer"; after a sign-out
     * the next person sees only their own.
     */
    @Test
    fun p383_theComputerPageShowsOnlyTheSignedInPersonsName() {
        val (nameA, nameB) = "user.a@example.com" to "user.b@example.com"
        fun computerPage() {
            screen()
            compose.onNodeWithText("More").performClick()
            compose.onNodeWithText(Tool.COMPUTER.title).performScrollTo().performClick()
            compose.waitUntil(5_000) { shows(com.example.erp.app.hybrid.ComputerWords.STEPS) }
        }
        val route = com.example.erp.app.hybrid.HybridRoute
        val (on, scope) = route.ON to route.scope
        // Bluetooth switched off is no reason against the page: it says so at the scan.
        shadowOf(app.packageManager).setSystemFeature(android.content.pm.PackageManager.FEATURE_BLUETOOTH_LE, true)
        shadowOf(app.getSystemService(android.bluetooth.BluetoothManager::class.java).adapter).setEnabled(false)
        route.ON = true
        route.scope = { KeyScope.of("login.example.org") }
        try {
            signInAndOpen(answer("signin_user" to nameA))
            computerPage()
            assertTrue(shows(nameA))
            screens.forEach { it.pause().stop().destroy() }
            screens.clear()
            Session.back()
            account.signOut(null)
            lockFile.edit().putString(PhoneLock.WRAPPED, "another-locked-data-key").commit()
            signInAndOpen(answer("user" to "b@example.com", "full_name" to "Person B", "signin_user" to nameB))
            computerPage()
            assertTrue(shows(nameB))
            assertFalse("the earlier person's name", shows(nameA))
        } finally {
            route.ON = on
            route.scope = scope
        }
    }

    /** The review of 4a238991e: a sign-up link's fingerprint question, asked for in those seconds. */
    @Test
    fun aFingerprintQuestionOfTheSignUpReadsNoLockWhileTheSignOutRuns() {
        PlayedKeyStore.install()
        assertTrue(account.beginSignOut())
        val activity = screen().get()
        var answer: String? = "not answered"
        val next: (String?) -> Unit = { answer = it }
        MainActivity::class.java.getDeclaredMethod("withLockKey", String::class.java, Function1::class.java).apply { isAccessible = true }.invoke(activity, "No key was made.", next)
        assertEquals("no words: they would stay on the sign-up's page after the sign-out", "not answered", answer)
        assertNull("not read as a key the phone removed", PhoneLock(app).loss)
        assertTrue("the lock's file is left to the wipe", lockFile.contains(PhoneLock.WRAPPED))
    }

    private companion object {
        const val REQUEST = "Your phone becomes your key." // the lead of "Request access"
    }
}
