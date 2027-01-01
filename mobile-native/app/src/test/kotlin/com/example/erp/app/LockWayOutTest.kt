package com.example.erp.app

import android.content.Context
import android.provider.Settings
import android.util.Base64
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createEmptyComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import com.example.erp.core.KeyLoss
import com.example.erp.core.KeyScope
import com.example.erp.core.SignInConfig
import com.example.erp.core.Tracer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.android.controller.ActivityController
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** The app's own screen on Android 10 while the lock's key is not found: the page says "Restart your phone.", and the way out is there after that restart. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [29])
class LockWayOutTest {
    @get:Rule val compose = createEmptyComposeRule()
    private val app get() = RuntimeEnvironment.getApplication()
    private val oneAccount = Account::class.java.getDeclaredField("one").apply { isAccessible = true }
    private val oneBefore = oneAccount.get(null)
    private val oneDesk = SignupDesk::class.java.getDeclaredField("one").apply { isAccessible = true }
    private val deskBefore = oneDesk.get(null)

    @After
    fun restore() {
        oneAccount.set(null, oneBefore)
        oneDesk.set(null, deskBefore)
        PlayedKeys.fresh()
        PhoneLock(app).forgetLoss()
        Session.lock()
        Session.back() // its "left at" is of this test's clock: the next class starts earlier and would be locked
    }

    /** Work on the phone, a lock key that is not found, and the app's own screen; [open]: the app is open meanwhile; [holds]: what the key store says. */
    private fun started(open: Boolean = false, holds: (String) -> java.security.Key? = { null }): ActivityController<MainActivity> {
        Session.open(ByteArray(32) { 9 })
        assertTrue(Safe(app).put("work", "not sent yet"))
        if (!open) Session.lock()
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().putString(PhoneLock.WRAPPED, Base64.encodeToString(ByteArray(60), Base64.NO_WRAP)).commit()
        PlayedKeys.holds = holds
        val base = "https:" + "//erp.example.invalid"
        val account = Account(app, SignInConfig(base, "client-1", "erp.example.invalid", "/signed-in"), "0.1.0", PhoneLock(app), Tracer())
        oneAccount.set(null, account)
        oneDesk.set(null, SignupDesk(app, account, HttpTransport(base, "0.1.0", base), KeyScope.of("example.invalid")!!, base to base, "erp.example.invalid", main = { it() }, worker = { it() }))
        boots(5)
        return shown()
    }

    private fun shown() = Robolectric.buildActivity(MainActivity::class.java).setup().also { compose.waitForIdle() }

    private fun boots(count: Int) = Settings.Global.putInt(app.contentResolver, Settings.Global.BOOT_COUNT, count)

    /** The app is closed and opened again; [phone]: the whole phone was started again in between. */
    private fun ActivityController<MainActivity>.openedAgain(phone: Boolean): ActivityController<MainActivity> {
        pause().stop().destroy()
        if (phone) boots(6)
        return shown()
    }

    private fun count(text: String) = compose.onAllNodesWithText(text).fetchSemanticsNodes().size

    /** Offered after a restart, the store recovers, and the person taps through the warning: nothing goes, the normal question is back. */
    @Test
    fun aKeyThatIsThereAgainIsKeptThoughThePersonSaysYes() {
        val screen = started().openedAgain(phone = true)
        compose.onNode(hasText(SET_UP_AGAIN) and hasClickAction()).performScrollTo().performClick()
        compose.waitForIdle()
        PlayedKeys.holds = { javax.crypto.spec.SecretKeySpec(ByteArray(32), "AES") }
        compose.onAllNodes(hasText(SET_UP_AGAIN) and hasClickAction())[1].performClick()
        compose.waitForIdle()
        assertNull(PhoneLock(app).loss)
        assertTrue("work" in Safe(app).names())
        compose.onNodeWithText("Open with fingerprint").performScrollTo().assertIsDisplayed()
        assertEquals("the offer is gone", 0, count(SET_UP_AGAIN))
        assertEquals("and its sentence", 0, count("Restart your phone."))
        screen.pause().stop().destroy()
    }

    /** On Android 12 and newer the page says exactly "Restart your phone.", also after many questions over hours, and never shows the button. */
    @Test
    @Config(sdk = [35])
    fun fromAndroid12ThePageSaysRestartHoweverLongAndShowsNoButton() {
        val screen = started { throw PlayedKeys.fault() }
        repeat(6) {
            compose.onNodeWithText("Open with fingerprint").performScrollTo().performClick()
            compose.waitForIdle()
            assertEquals("question ${it + 1}", 1, count("Restart your phone."))
            assertEquals("no other sentence of it", 1, compose.onAllNodes(hasText("Restart your phone", substring = true)).fetchSemanticsNodes().size)
            assertEquals("no button", 0, count(SET_UP_AGAIN))
            org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofMinutes(20))
        }
        assertNull(PhoneLock(app).loss)
        assertTrue("work" in Safe(app).names())
        screen.pause().stop().destroy()
    }

    private val healthy: (String) -> java.security.Key? = { javax.crypto.spec.SecretKeySpec(ByteArray(32), "AES") }

    private fun lockedWithTheWorkKept(why: String) {
        compose.waitForIdle()
        assertTrue("$why: locked", !Session.isOpen)
        compose.onNodeWithText("Restart your phone.").performScrollTo().assertIsDisplayed()
        assertEquals("$why: no button before a restart", 0, count(SET_UP_AGAIN))
        assertNull(why, PhoneLock(app).loss)
        assertTrue("$why: the work stays", "work" in Safe(app).names())
    }

    /** The screen lock is removed in the phone's settings while the app is open: it is locked when the person comes back. */
    @Test
    fun anOpenAppLocksWhenItComesBackAndItsKeyIsNotFound() {
        val screen = started(open = true, holds = healthy)
        assertTrue(Session.isOpen)
        screen.pause().stop()
        PlayedKeys.holds = { null }
        screen.restart().resume()
        lockedWithTheWorkKept("back in front")
        screen.pause().stop().destroy()
    }

    /** Left with a fingerprint question open: the look waits for the question's end and is not forgotten. */
    @Test
    fun theLookOwedToAnOpenQuestionIsMadeAtItsEnd() {
        for (end in listOf(LockResult.Cancelled, LockResult.Confirmed)) {
            val screen = started(open = true, holds = healthy)
            var told: LockResult? = null
            val answer = question(screen) { told = it }
            screen.pause().stop()
            PlayedKeys.holds = { null }
            screen.restart().resume()
            assertTrue("the question is still open", Session.isOpen)
            answer(end)
            assertEquals("the page hears its own answer", end, told)
            lockedWithTheWorkKept("$end")
            screen.pause().stop().destroy()
        }
    }

    /** A match reaches its page before the owed look locks the app: what the page keeps at once is in the outbox, and no second question opens. */
    @Test
    fun aConfirmedItemIsKeptBeforeTheOwedLookLocksTheApp() {
        OutboxStoreTest.newStore()
        val screen = started(open = true, holds = healthy)
        val box = OutboxStore.of(app)
        box.user = { "a@example.com" }
        fun item(id: String) = com.example.erp.core.Pending(id, com.example.erp.core.Attendance.CHECK_IN, mapOf("payload" to "{}"), "Check in", "own|S1|2026-12-30", "in|S1|$id", "a@example.com", 1_800_000_000_000L, com.example.erp.core.Outbox.ONE_DAY_MS)
        var kept: Boolean? = null
        var keptLater: Boolean? = null
        var second: LockResult? = null
        var opened = false
        val answer = question(screen) { result ->
            assertEquals(LockResult.Confirmed, result)
            assertTrue("still open", Session.isOpen)
            kept = box.keep(item("req-0000000000000001"))
            // What a page does only after this answer (every save over the network) comes after the lock.
            android.os.Handler(android.os.Looper.getMainLooper()).post { keptLater = box.keep(item("req-0000000000000002")) }
            val opens: ((LockResult) -> Unit) -> (() -> Unit) = { opened = true; {} }
            val told: (LockResult) -> Unit = { second = it }
            call(screen, "guarded", Function1::class.java to opens, Function1::class.java to told)
        }
        screen.pause().stop()
        PlayedKeys.holds = { null }
        screen.restart().resume()
        answer(LockResult.Confirmed)
        assertTrue("locked at once", !Session.isOpen)
        assertEquals("kept by the page", true, kept)
        assertTrue("no question opens on the way", !opened && second is LockResult.Trouble)
        lockedWithTheWorkKept("confirmed")
        org.robolectric.shadows.ShadowLooper.idleMainLooper()
        assertEquals("nothing is kept after the lock", false, keptLater)
        Session.open(ByteArray(32) { 9 })
        assertEquals("in the outbox after the next opening", listOf("req-0000000000000001"), box.waiting.map { it.id })
        Session.lock()
        screen.pause().stop().destroy()
        OutboxStoreTest.newStore()
    }

    /** Every other end of a question: the look first, then the page hears it from a locked app. */
    @Test
    fun aQuestionThatWasNotConfirmedIsToldAfterTheLook() {
        val screen = started(open = true, holds = healthy)
        var open: Boolean? = null
        val answer = question(screen) { open = Session.isOpen }
        screen.pause().stop()
        PlayedKeys.holds = { null }
        screen.restart().resume()
        answer(LockResult.Cancelled)
        assertEquals(false, open)
        screen.pause().stop().destroy()
    }

    /** A match with nothing owed: the app stays open and no look is made for it. */
    @Test
    fun aMatchedQuestionLooksForNothing() {
        val screen = started(open = true, holds = healthy)
        val looks = countedLooks()
        val answer = question(screen) {}
        answer(LockResult.Confirmed)
        assertEquals(0, looks())
        assertTrue(Session.isOpen)
        Session.lock()
        screen.pause().stop().destroy()
    }

    /** On Android 12 and newer a question's end makes no look, owed or not, also when the app was locked meanwhile. */
    @Test
    @Config(sdk = [35])
    fun fromAndroid12AQuestionsEndMakesNoLook() {
        val screen = started(open = true, holds = healthy)
        val answer = question(screen) {}
        screen.pause().stop()
        screen.restart().resume()
        val looks = countedLooks()
        answer(LockResult.Cancelled)
        assertEquals("nothing is owed", 0, looks())
        val again = question(screen) {}
        Session.lock()
        again(LockResult.Confirmed)
        assertEquals("nor after a lock", 0, looks())
        screen.pause().stop().destroy()
    }

    /** Before a key is made at sign-up: a look that locks the app ends the step with the reason; a fault lets it go on. */
    @Test
    fun aSignUpStepStopsWhenItsLookLocksTheApp() {
        val screen = started(open = true, holds = healthy)
        val said = mutableListOf<String?>()
        val next: (String?) -> Unit = { said += it }
        fun step() = call(screen, "withLockKey", String::class.java to "not made", Function1::class.java to next)
        step()
        PlayedKeys.holds = { throw PlayedKeys.fault() }
        step()
        assertEquals(listOf(null, null), said)
        assertTrue(Session.isOpen)
        PlayedKeys.holds = { null }
        step()
        assertEquals(listOf(null, null, "Restart your phone."), said)
        lockedWithTheWorkKept("the step")
        screen.pause().stop().destroy()
    }

    /** The sign-up's copy of "Restart your phone." ends with the look that finds the key, at a return or a match; every other sentence stays. */
    @Test
    fun theSignUpsCopyOfTheSentenceEndsWhenTheKeyIsFound() {
        val held = oneDesk
        fun desk() = held.get(null) as SignupDesk
        val screen = started(open = true, holds = healthy)
        val next: (String?) -> Unit = { desk().trouble = it }
        fun lockedInAStep() {
            PlayedKeys.holds = { null }
            call(screen, "withLockKey", String::class.java to "not made", Function1::class.java to next)
            assertEquals("Restart your phone.", desk().trouble)
        }
        fun look() = call(screen, "readLock", String::class.java to null)
        fun lockedInAStepAgain() {
            Session.open(ByteArray(32) { 9 })
            lockedInAStep()
        }
        lockedInAStep()
        PlayedKeys.holds = healthy
        look()
        assertNull("the key is there", desk().trouble)
        compose.waitForIdle()
        assertEquals(0, count("Restart your phone."))

        Session.open(ByteArray(32) { 9 })
        lockedInAStep()
        PlayedKeys.holds = healthy
        val opened: (androidx.fragment.app.FragmentActivity, (LockResult) -> Unit) -> Unit = { _, done -> done(LockResult.Opened(ByteArray(32) { 9 })) }
        call(screen, "touch", Function2::class.java to opened)
        assertTrue(Session.isOpen)
        assertNull("opened with a match", desk().trouble)

        lockedInAStep()
        desk().trouble = "Another sentence."
        PlayedKeys.holds = healthy
        look()
        assertEquals("other troubles stay", "Another sentence.", desk().trouble)
        desk().trouble = "Restart your phone." // of the sign-in key, with the lock's key never silent
        look()
        assertEquals("the sign-in key's own sentence stays", "Restart your phone.", desk().trouble)
        lockedInAStepAgain()
        PlayedKeys.holds = healthy
        SignupDesk::class.java.getDeclaredMethod("setNewKey", Boolean::class.javaPrimitiveType).apply { isAccessible = true }.invoke(desk(), true)
        look()
        assertEquals("beside \"Ask for a new key\" it stays", "Restart your phone.", desk().trouble)
        SignupDesk::class.java.getDeclaredMethod("setNewKey", Boolean::class.javaPrimitiveType).apply { isAccessible = true }.invoke(desk(), false)

        // The step's look finds nothing twice and locks the app; the lock page's own look right after it finds the key.
        Session.open(ByteArray(32) { 9 })
        var looks = 0
        PlayedKeys.holds = { if (it == PhoneLock.ALIAS && looks++ < 2) null else healthy(it) }
        call(screen, "withLockKey", String::class.java to "not made", Function1::class.java to next)
        assertTrue("locked", !Session.isOpen)
        assertNull("no old copy is left", desk().trouble)
        screen.pause().stop().destroy()
    }

    /** The same after the screen was made anew: it knows of no earlier look. */
    @Test
    fun aNewScreenEndsTheOldSentenceToo() {
        val screen = started(open = true, holds = healthy)
        (oneDesk.get(null) as SignupDesk).trouble = "Restart your phone."
        val next = screen.openedAgain(phone = false)
        assertNull("the key is there", (oneDesk.get(null) as SignupDesk).trouble)
        Session.lock()
        next.pause().stop().destroy()
    }

    /** Below Android 12 the lock page does not show the sign-up's copy of its sentence. */
    @Test
    fun theLockPageShowsNoSentenceOfTheSignUp() = assertEquals(0, onTheLockPage("Restart your phone."))

    /** A refusal of the sign-up still appears there. */
    @Test
    fun theLockPageStillShowsARefusalOfTheSignUp() = assertEquals(1, onTheLockPage(SignupDesk.NOT_ASKED))

    /** From Android 12 on it is as it was. */
    @Test
    @Config(sdk = [35])
    fun fromAndroid12TheLockPageIsAsItWas() = assertEquals(1, onTheLockPage("Restart your phone."))

    /** How often the lock page shows [sentence] of the sign-up while the lock's key is there. */
    private fun onTheLockPage(sentence: String): Int {
        val screen = started(holds = healthy)
        val desk = oneDesk.get(null) as SignupDesk
        desk.trouble = sentence
        // The question on arrival fails on a test phone without a sensor, and the lock's own sentence comes first: read again without it.
        call(screen, "readLock", String::class.java to null)
        compose.waitForIdle()
        assertEquals("the lock itself has nothing to say", 0, compose.onAllNodes(hasText("fingerprint sensor did not answer", substring = true)).fetchSemanticsNodes().size)
        assertEquals("the sign-up still has it", sentence, desk.trouble)
        assertEquals("the lock page", 1, count("Open with fingerprint"))
        return count(sentence).also { screen.pause().stop().destroy() }
    }

    /** A look that locks the app takes the re-key's camera with it; one that does not leaves it. */
    @Test
    fun theReKeysCameraNeverStaysOverTheLockPage() {
        val screen = started(open = true, holds = healthy)
        val desk = oneDesk.get(null) as SignupDesk
        val cue = openCamera(desk)
        fun look() = call(screen, "readLock", String::class.java to null)
        PlayedKeys.holds = { throw PlayedKeys.fault() }
        look()
        assertEquals("open: the camera stays", cue, desk.cue)
        PlayedKeys.holds = { null }
        look()
        assertNull("locked: it goes", desk.cue)
        lockedWithTheWorkKept("the camera")

        // Locked by the background sending's look, and the key is there again at the lock page's own.
        PlayedKeys.holds = healthy
        look()
        Session.open(ByteArray(32) { 9 })
        openCamera(desk)
        var looks = 0
        PlayedKeys.holds = { if (it == PhoneLock.ALIAS && looks++ < 2) null else healthy(it) }
        kotlin.concurrent.thread { SendJob.lockKeyNow(app) }.join(10_000)
        assertTrue(!Session.isOpen)
        org.robolectric.shadows.ShadowLooper.idleMainLooper()
        assertNull("locked by the job: it goes too", desk.cue)
        screen.pause().stop().destroy()
    }

    /** A healthy phone: a lock whose key is found takes no face check away. */
    @Test
    fun aHealthyLockLeavesTheFaceCheck() {
        val screen = started(open = true, holds = healthy)
        val desk = oneDesk.get(null) as SignupDesk
        val cue = openCamera(desk)
        Session.lock()
        call(screen, "readLock", String::class.java to null)
        assertEquals(cue, desk.cue)
        desk.closeCamera()
        screen.pause().stop().destroy()
    }

    private fun openCamera(desk: SignupDesk) = com.example.erp.core.RekeyCue("sample", com.example.erp.core.Cue.TURN_LEFT, java.time.Instant.MAX).also {
        SignupDesk::class.java.getDeclaredMethod("setCue", com.example.erp.core.RekeyCue::class.java).apply { isAccessible = true }.invoke(desk, it)
    }

    /** The key was just made and is not found at the first look: the step hears why, never that it may go on. */
    @Test
    fun aKeyNotFoundRightAfterItWasMadeEndsTheStep() {
        val screen = started(open = true, holds = healthy)
        val said = mutableListOf<String?>()
        val next: (String?) -> Unit = { said += it }
        fun made() = call(screen, "made", LockResult::class.java to LockResult.Opened(ByteArray(32) { 9 }), String::class.java to "not made", Function1::class.java to next)
        made()
        PlayedKeys.holds = { null }
        made()
        assertEquals(listOf(null, "Restart your phone."), said)
        lockedWithTheWorkKept("just made")
        screen.pause().stop().destroy()
    }

    /** The key is not found right after a match opened the app: locked again, nothing erased. */
    @Test
    fun aKeyNotFoundRightAfterAnUnlockLocksAgain() {
        val screen = started()
        val opened: (androidx.fragment.app.FragmentActivity, (LockResult) -> Unit) -> Unit = { _, done -> done(LockResult.Opened(ByteArray(32) { 9 })) }
        call(screen, "touch", Function2::class.java to opened)
        lockedWithTheWorkKept("right after the match")
        screen.pause().stop().destroy()
    }

    /** The background sending's look locks the app in front: its page says why at once. */
    @Test
    fun aLockByTheBackgroundSendingShowsWhy() {
        val screen = started(open = true, holds = healthy)
        PlayedKeys.holds = { null }
        kotlin.concurrent.thread { SendJob.lockKeyNow(app) }.join(10_000)
        assertTrue("locked before the main thread did anything", !Session.isOpen)
        org.robolectric.shadows.ShadowLooper.idleMainLooper()
        lockedWithTheWorkKept("the job")
        screen.pause().stop().destroy()
    }

    private fun call(screen: ActivityController<MainActivity>, name: String, vararg given: Pair<Class<*>, Any?>) {
        MainActivity::class.java.getDeclaredMethod(name, *given.map { it.first }.toTypedArray()).apply { isAccessible = true }
            .invoke(screen.get(), *given.map { it.second }.toTypedArray())
    }

    /** One guarded question of the screen, answered by what this gives back. */
    private fun question(screen: ActivityController<MainActivity>, done: (LockResult) -> Unit): (LockResult) -> Unit {
        var answer: (LockResult) -> Unit = {}
        val opens: ((LockResult) -> Unit) -> (() -> Unit) = { answer = it; {} }
        call(screen, "guarded", Function1::class.java to opens, Function1::class.java to done)
        return answer
    }

    /** The looks for the lock's key from now on; the key is there. */
    private fun countedLooks(): () -> Int {
        var looks = 0
        PlayedKeys.holds = { if (it == PhoneLock.ALIAS) looks++; healthy(it) }
        return { looks }
    }

    /** With the app open nobody waits for the lock's key: the sign-in pages say nothing of a fault. */
    @Test
    fun anOpenAppNeverSaysRestartForTheLock() {
        val screen = started(open = true) { throw PlayedKeys.fault() }
        assertTrue(Session.isOpen)
        assertEquals("not the lock page", 0, count("Open with fingerprint"))
        assertTrue("a page that can say what is wrong", compose.onAllNodesWithText("Your phone becomes your key.").fetchSemanticsNodes().isNotEmpty())
        assertEquals(0, count("Restart your phone."))
        Session.lock()
        screen.pause().stop().destroy()
    }

    @Test
    fun theWayOutIsInSightAfterARestartOfThePhoneAndErasesOnlyAfterTheWarning() {
        var screen = started()
        compose.onNodeWithText("Restart your phone.").performScrollTo().assertIsDisplayed()
        assertEquals("not at the first start", 0, count(SET_UP_AGAIN))
        screen = screen.openedAgain(phone = false)
        compose.onNodeWithText("Restart your phone.").performScrollTo().assertIsDisplayed()
        assertEquals("nor after the app alone was closed", 0, count(SET_UP_AGAIN))
        screen = screen.openedAgain(phone = true)
        compose.onNodeWithText("Restart your phone.").performScrollTo().assertIsDisplayed()
        val button = compose.onNode(hasText(SET_UP_AGAIN) and hasClickAction())
        button.performScrollTo().assertIsDisplayed()
        assertNull(PhoneLock(app).loss)
        assertTrue("nothing went by itself", "work" in Safe(app).names())
        button.performClick()
        compose.waitForIdle()
        compose.onNodeWithText(SET_UP_AGAIN_WARNING).assertIsDisplayed()
        assertTrue("nothing went before the answer", "work" in Safe(app).names())
        compose.onAllNodes(hasText(SET_UP_AGAIN) and hasClickAction())[1].performClick()
        compose.waitForIdle()
        assertEquals(KeyLoss.SET_UP_AGAIN, PhoneLock(app).loss)
        assertTrue(Safe(app).names().isEmpty())
        compose.onNodeWithText("Your key is gone").assertIsDisplayed()
        assertEquals("never where the key is really gone", 0, compose.onAllNodesWithText("Restart your phone.").fetchSemanticsNodes().size)
        screen.pause().stop().destroy()
    }
}
