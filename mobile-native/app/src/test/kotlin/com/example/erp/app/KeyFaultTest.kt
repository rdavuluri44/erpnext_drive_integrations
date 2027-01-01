package com.example.erp.app

import android.content.Context
import android.os.Build
import android.security.keystore.KeyPermanentlyInvalidatedException
import android.util.Base64
import androidx.biometric.BiometricPrompt
import androidx.biometric.BiometricViewModel
import androidx.fragment.app.FragmentActivity
import androidx.lifecycle.ViewModelProvider
import com.example.erp.core.KeyLoss
import com.example.erp.core.KeyState
import java.io.File
import java.security.Key
import java.security.KeyStore
import java.security.InvalidKeyException
import java.security.ProviderException
import java.time.Duration
import java.util.concurrent.TimeUnit
import javax.crypto.Cipher
import javax.crypto.SecretKey
import javax.crypto.spec.SecretKeySpec
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowLooper.idleMainLooper
import org.robolectric.shadows.ShadowSystemClock
import org.robolectric.util.ReflectionHelpers

/**
 * A passing fault of the phone's key store is not a lost key: nothing is erased, the app stays locked, and the same key opens
 * it afterwards. Only a key the store clearly calls gone is erased, as before. The store is played ([PlayedKeys]) with the
 * exceptions Android's own throws; how a real phone fails is known only from Android's source.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class KeyFaultTest {
    private val app = RuntimeEnvironment.getApplication()
    private val screen = Robolectric.buildActivity(FragmentActivity::class.java).setup()
    private val lock = PhoneLock(app)
    private val chipKey = SecretKeySpec(ByteArray(32) { 7 }, "AES")
    private val dataKey = ByteArray(32) { 9 }
    private val others = setOf(SendSafe.ALIAS, ReceiverChip.ALIAS, AppKey.PREFIX + "x", com.example.erp.face.ChipKey.ALIAS, PhoneReports.KeyStoreLock.ALIAS)
    private val lockFile get() = app.getSharedPreferences("lock", Context.MODE_PRIVATE)
    private val chatFile get() = File(ChatStore.dir(app), "store")

    // Other tests leave their own played chip or lock in these; here both ask the played store, as the real ones do.
    private val chipBefore = SendSafe.chip
    private val reportLockBefore = PhoneReports.lock

    /** What a store that does not answer throws: the first two are Android's own from 12 on. */
    private val faults = listOf(PlayedKeys.fault(), PlayedKeys.fault(PlayedKeys.NO_CHIP), java.security.KeyStoreException("no answer"), ProviderException("no answer"))

    /** A phone with its key, unsent work in the safe, a chat store, an enrolled sign-in key; the app is locked. */
    @Before
    fun aPhoneInUse() {
        SendSafe.chip = object : SendSafe.Chip by PlayedChip() { override fun forget() = ChipKey.gone(SendSafe.ALIAS) }
        PhoneReports.lock = PhoneReports.KeyStoreLock
        val cipher = Cipher.getInstance(PhoneLock.AES_GCM).apply { init(Cipher.ENCRYPT_MODE, chipKey) }
        lockFile.edit().clear().putString(PhoneLock.WRAPPED, Base64.encodeToString(cipher.iv + cipher.doFinal(dataKey), Base64.NO_WRAP)).commit()
        Session.open(dataKey.copyOf())
        assertTrue(Safe(app).put("work", "not sent yet"))
        Session.lock()
        chatFile.apply { parentFile!!.mkdirs(); writeText("kept") }
        SignupStore(app).apply { making("sample", ByteArray(32)); taken() }
        PlayedKeys.names += others + PhoneLock.ALIAS
        PlayedKeys.holds = ::healthy
        boots(5)
    }

    @After
    fun close() {
        Session.lock()
        PlayedKeys.fresh()
        SendSafe.chip = chipBefore
        PhoneReports.lock = reportLockBefore
    }

    private fun healthy(alias: String): Key? = chipKey.takeIf { alias == PhoneLock.ALIAS && alias in PlayedKeys.names }

    private fun prompt() = screen.get().supportFragmentManager.findFragmentByTag("androidx.biometric.BiometricFragment") != null

    /** Another key in the store: it is there, but its use answers [why]; null: it works. */
    private fun keyThat(why: () -> Exception?) = object : SecretKey {
        override fun getAlgorithm() = "AES"
        override fun getFormat() = "RAW"
        override fun getEncoded(): ByteArray = why()?.let { throw it } ?: chipKey.encoded
    }

    /** The store's key says [first] at its first use and [second] from the second look on (null: it works). Gives the looks at its use. */
    private fun keySays(first: Exception?, second: Exception?): PlayedKeys.Looks {
        val looks = PlayedKeys.Looks()
        PlayedKeys.holds = { alias -> if (alias == PhoneLock.ALIAS) keyThat { if (looks.now() == 1) first else second } else null }
        return looks
    }

    private fun destroyed() = KeyPermanentlyInvalidatedException()

    /** The time between the two looks passes. */
    private fun pausePasses() = idleMainLooper(ChipKey.LOOK_AGAIN_MS, TimeUnit.MILLISECONDS)

    private fun sentence() = (ask(lock::open) as? LockResult.Trouble)?.sentence

    /** What the phone says of its own starts; -1: it cannot be read. */
    private fun boots(count: Int) = android.provider.Settings.Global.putInt(app.contentResolver, android.provider.Settings.Global.BOOT_COUNT, count)

    /** One more question without an answer, after which the way on is offered. */
    private fun offeredAfterAQuestion(why: String, question: (FragmentActivity, (LockResult) -> Unit) -> Any? = lock::open) {
        assertEquals(why, RESTART, (ask(question) as? LockResult.Trouble)?.sentence)
        assertTrue("$why: \"Set up again\" is offered", lock.offered)
    }

    /** One more question without an answer: the short sentence, never the button. */
    private fun restartOnlyAfterAQuestion(why: String, question: (FragmentActivity, (LockResult) -> Unit) -> Any? = lock::open) {
        assertEquals(why, RESTART, (ask(question) as? LockResult.Trouble)?.sentence)
        assertFalse("$why: no \"Set up again\"", lock.offered)
    }

    private fun minutesPass(minutes: Long) = ShadowSystemClock.advanceBy(Duration.ofMinutes(minutes))

    private fun ask(question: (FragmentActivity, (LockResult) -> Unit) -> Any?): LockResult? {
        var answer: LockResult? = null
        question(screen.get()) { answer = it }
        idleMainLooper()
        if (answer == null) pausePasses()
        return answer
    }

    /** Opens the app with a match: the prompt's own answer, for the very question it was asked. */
    private fun openWithAMatch(): ByteArray {
        var answer: LockResult? = null
        lock.open(screen.get()) { answer = it }
        idleMainLooper()
        assertNull("the question is open", answer)
        match()
        return (answer as LockResult.Opened).dataKey
    }

    /** The open question gets a match. */
    private fun match() {
        val asked = ViewModelProvider(screen.get())[BiometricViewModel::class.java]
        val question = ReflectionHelpers.callInstanceMethod<BiometricPrompt.CryptoObject>(asked, "getCryptoObject")
        val match = ReflectionHelpers.callConstructor(
            BiometricPrompt.AuthenticationResult::class.java,
            ReflectionHelpers.ClassParameter.from(BiometricPrompt.CryptoObject::class.java, question),
            ReflectionHelpers.ClassParameter.from(Int::class.javaPrimitiveType, BiometricPrompt.AUTHENTICATION_RESULT_TYPE_BIOMETRIC),
        )
        ReflectionHelpers.callInstanceMethod<BiometricPrompt.AuthenticationCallback>(asked, "getClientCallback").onAuthenticationSucceeded(match)
    }

    private fun nothingWent(why: String) {
        assertEquals("$why: every key stays", others + PhoneLock.ALIAS, PlayedKeys.names.toSet())
        assertNull(why, lock.loss)
        assertEquals("$why: the unsent work stays", setOf("work"), Safe(app).names())
        assertTrue("$why: the chat store stays", chatFile.exists())
        assertTrue("$why: the sign-in key is still known", SignupStore(app).enrolled)
        assertFalse("$why: the app stays locked", Session.isOpen)
        assertNull("$why: nothing kept can be read", Safe(app).get("work"))
    }

    private fun opensAgain(why: String) {
        PlayedKeys.holds = ::healthy
        assertEquals(why, KeyState.PRESENT, lock.state())
        val opened = openWithAMatch()
        assertArrayEquals(why, dataKey, opened)
        Session.open(opened)
        assertEquals("$why: the work is there", "not sent yet", Safe(app).get("work"))
    }

    private fun allWent(why: String) {
        assertEquals("$why: every key went", emptySet<String>(), PlayedKeys.names.toSet())
        assertEquals(why, KeyLoss.NEW_FINGERPRINT, lock.loss)
        assertTrue("$why: an administrator has to remove the old sign-in key", lock.lostEnrolled)
        assertFalse(why, lockFile.contains(PhoneLock.WRAPPED))
        assertTrue("$why: the safe is empty", Safe(app).names().isEmpty())
        assertFalse("$why: the chat store went", chatFile.exists())
        assertFalse(why, SignupStore(app).enrolled)
        assertFalse(why, Session.isOpen)
        assertFalse("$why: no question was opened", prompt())
    }

    /** Start of the app and coming back to it. */
    @Test
    fun aFaultWhenTheAppLooksForItsKeyErasesNothing() {
        PlayedKeys.holds = { throw PlayedKeys.fault() }
        assertFalse("as Android's store answers", KeyStore.getInstance(PhoneLock.STORE).apply { load(null) }.containsAlias(PhoneLock.ALIAS))
        for (fault in faults) {
            PlayedKeys.holds = { throw fault }
            repeat(3) { assertEquals("$fault", KeyState.PRESENT, lock.state()) }
            nothingWent("$fault")
        }
        opensAgain("the store answers again")
    }

    /** The fingerprint question, of the door and of a decision: the sentence, no question opened, and it can be asked again. */
    @Test
    fun aFaultAtTheFingerprintQuestionErasesNothingAndCanBeTriedAgain() {
        for (fault in faults) {
            PlayedKeys.holds = { throw fault }
            repeat(3) {
                for (answer in listOf(ask(lock::open), ask { a, done -> lock.confirm(a, "Sample", done) })) {
                    assertEquals("$fault", RESTART, (answer as? LockResult.Trouble)?.sentence)
                }
            }
            assertFalse("no question was opened", prompt())
            nothingWent("$fault")
        }
        opensAgain("the store answers again")
    }

    /** Not found is believed only the second time: the key is there again, or the second look fails. */
    @Test
    fun aKeyNotFoundOnlyOnceIsNotLost() {
        for (second in listOf<(String) -> Key?>(::healthy, { throw PlayedKeys.fault() })) {
            for (question in listOf({ assertEquals(KeyState.PRESENT, lock.state()) }, { assertFalse(ask(lock::open) is LockResult.Erased) })) {
                var looks = 0
                PlayedKeys.holds = { if (looks++ == 0) null else second(it) }
                question()
                assertEquals("looked twice", 2, looks)
                nothingWent("not found once")
                screen.get().supportFragmentManager.fragments.forEach { screen.get().supportFragmentManager.beginTransaction().remove(it).commitNow() }
            }
        }
    }

    private fun reallyGone(why: String, answer: (String) -> Key?, look: () -> Unit) {
        PlayedKeys.holds = answer
        look()
        allWent(why)
        assertEquals(why, KeyState.LOST, lock.state())
    }

    @Test
    fun aDestroyedKeyStillErasesWhenTheAppLooksForIt() = reallyGone("destroyed", { throw PlayedKeys.destroyed() }) { assertEquals(KeyState.LOST, lock.state()) }

    @Test
    fun aKeyNotFoundTwiceStillErasesWhenTheAppLooksForIt() = reallyGone("not found", { null }) { assertEquals(KeyState.LOST, lock.state()) }

    @Test
    fun aDestroyedKeyStillErasesAtTheFingerprintQuestion() = reallyGone("destroyed", { throw PlayedKeys.destroyed() }) { assertEquals(LockResult.Erased, ask(lock::open)) }

    @Test
    fun aKeyNotFoundTwiceStillErasesAtTheFingerprintQuestion() = reallyGone("not found", { null }) { assertEquals(LockResult.Erased, ask(lock::open)) }

    /** Not found at the first look, called destroyed at the second. */
    @Test
    fun aKeyNotFoundAndThenDestroyedStillErases() {
        var looks = 0
        reallyGone("not found, then destroyed", { if (looks++ == 0) null else throw PlayedKeys.destroyed() }) { assertEquals(KeyState.LOST, lock.state()) }
        assertEquals("looked twice", 2, looks)
    }

    /** The store gives the key out and only its use says that a new fingerprint destroyed it. */
    @Test
    fun aKeyDestroyedAtItsUseStillErases() {
        PlayedKeys.holds = { keyThat { KeyPermanentlyInvalidatedException() } }
        assertEquals(LockResult.Erased, ask(lock::open))
        allWent("destroyed at its use")
    }

    /** (a) Destroyed at the first look, good at the second: nothing goes, the main thread is free in between, and the app opens. */
    @Test
    fun aKeyCalledDestroyedOnceErasesNothingAndOpensTheApp() {
        val looks = keySays(destroyed(), null)
        var answer: LockResult? = null
        lock.open(screen.get()) { answer = it }
        idleMainLooper()
        assertEquals("the second look comes later, not on a held-up screen", 1, looks.count)
        assertNull(answer)
        assertFalse("no question in the pause", prompt())
        nothingWent("in the pause")
        pausePasses()
        assertEquals("looked twice", 2, looks.count)
        assertNull("the question is open", answer)
        assertTrue(prompt())
        nothingWent("good at the second look")
        match()
        assertArrayEquals(dataKey, (answer as LockResult.Opened).dataKey)
    }

    /** (b) Destroyed, then any other error: a fault, so nothing goes. */
    @Test
    fun aKeyCalledDestroyedAndThenAFaultErasesNothing() {
        for (second in listOf(ProviderException("no answer"), InvalidKeyException("no answer"))) {
            val looks = keySays(destroyed(), second)
            assertEquals("$second", RESTART, sentence())
            assertEquals("$second: looked twice", 2, looks.count)
            assertFalse("no question was opened", prompt())
            nothingWent("$second")
        }
        opensAgain("the store answers again")
    }

    /** (c) Destroyed at both looks: all goes as before, at the second one and not earlier. */
    @Test
    fun aKeyCalledDestroyedTwiceErasesAtTheSecondLook() {
        val looks = keySays(destroyed(), destroyed())
        var answer: LockResult? = null
        lock.open(screen.get()) { answer = it }
        idleMainLooper()
        assertNull(answer)
        nothingWent("in the pause")
        pausePasses()
        assertEquals(LockResult.Erased, answer)
        assertEquals("looked exactly twice", 2, looks.count)
        allWent("destroyed twice")
        assertEquals(KeyState.LOST, lock.state())
    }

    /** (d) A fault at the first look is told at once: only "destroyed" is looked at again. */
    @Test
    fun aFaultAtTheFirstUseIsNotLookedAtAgain() {
        for ((first, times) in listOf(ProviderException("no answer") to 1, destroyed() to 2)) {
            val looks = keySays(first, ProviderException("no answer"))
            assertEquals("$first", RESTART, sentence())
            pausePasses()
            assertEquals("$first", times, looks.count)
            nothingWent("$first")
        }
    }

    /** What ends the question in the pause: no second look, no erase, no question; it is answered as closed, once. */
    @Test
    fun aQuestionEndedInThePauseDoesNothingMore() {
        for ((why, end) in listOf<Pair<String, (() -> Unit) -> Unit>>("the page closed it" to { close -> close() }, "the app was locked" to { _ -> Session.lock() })) {
            val looks = keySays(destroyed(), destroyed())
            Session.open(dataKey.copyOf())
            val answers = mutableListOf<LockResult>()
            val close = lock.confirm(screen.get(), "Sample") { answers += it }
            idleMainLooper()
            assertEquals(why, emptyList<LockResult>(), answers)
            end(close)
            pausePasses()
            close()
            assertEquals(why, listOf<LockResult>(LockResult.Cancelled), answers)
            assertEquals("$why: not looked at again", 1, looks.count)
            assertFalse(why, prompt())
            Session.lock()
            nothingWent(why)
        }
        opensAgain("asked again")
    }

    /** A sign-out in the pause: its wipe stands alone, and no "your key is gone" follows. */
    @Test
    fun aSignOutInThePauseIsNotFollowedByAnErase() {
        val looks = keySays(destroyed(), destroyed())
        var answer: LockResult? = null
        lock.open(screen.get()) { answer = it }
        idleMainLooper()
        lock.forget()
        pausePasses()
        assertEquals(LockResult.Cancelled, answer)
        assertEquals("not looked at again", 1, looks.count)
        assertNull(lock.loss)
        assertEquals(KeyState.NONE, lock.state())
        assertFalse(prompt())
    }

    /** Only the mark that a sign-out was asked for, set in the pause: the key and all it protects are left to that sign-out's wipe. */
    @Test
    fun theSignOutsMarkAloneInThePauseStopsTheSecondLook() {
        val looks = keySays(destroyed(), destroyed())
        var answer: LockResult? = null
        lock.open(screen.get()) { answer = it }
        idleMainLooper()
        try {
            signOutAsked(true)
            pausePasses()
            assertEquals(LockResult.Cancelled, answer)
            assertEquals("not looked at again", 1, looks.count)
            assertFalse(prompt())
            nothingWent("a sign-out is due")
        } finally {
            signOutAsked(false)
        }
    }

    /** The same mark in the background look's pause (played here at its first look): nothing is decided. */
    @Test
    fun theSignOutsMarkAloneStopsTheBackgroundLooksSecondOne() {
        val looks = PlayedKeys.Looks()
        PlayedKeys.holds = { keyThat { looks.now(); signOutAsked(true); destroyed() } }
        try {
            assertNull(SendJob.lockKeyNow(app))
            assertEquals("not looked at again", 1, looks.count)
            nothingWent("a sign-out is due")
        } finally {
            signOutAsked(false)
        }
    }

    private fun signOutAsked(due: Boolean) = app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit().putBoolean(Account.SIGN_OUT_DUE, due).commit()

    /** The screen itself went in the pause, without closing its question: a finishing one and a destroyed one. */
    @Test
    fun aScreenThatWentInThePauseStopsTheSecondLook() {
        for (destroy in listOf(false, true)) {
            val gone = Robolectric.buildActivity(FragmentActivity::class.java).setup()
            val looks = keySays(destroyed(), destroyed())
            var answer: LockResult? = null
            lock.open(gone.get()) { answer = it }
            idleMainLooper()
            if (destroy) gone.pause().stop().destroy() else gone.get().finish()
            assertTrue("the screen is finishing", destroy || gone.get().isFinishing)
            assertEquals("the screen is destroyed", destroy, gone.get().isDestroyed)
            pausePasses()
            assertEquals("destroyed: $destroy", LockResult.Cancelled, answer)
            assertEquals("destroyed: $destroy", 1, looks.count)
            nothingWent("destroyed: $destroy")
        }
    }

    /** A page closed in the pause only puts the erase off: the open app stays open, and the next question erases a key that is really gone. */
    @Test
    fun afterAPageClosedInThePauseTheNextQuestionErasesAKeyThatIsGone() {
        val looks = keySays(destroyed(), destroyed())
        Session.open(dataKey.copyOf())
        val close = lock.confirm(screen.get(), "Sample") {}
        idleMainLooper()
        close()
        pausePasses()
        assertEquals(1, looks.count)
        assertNull(lock.loss)
        assertTrue("the app was open and stays open", Session.isOpen)
        assertEquals("not sent yet", Safe(app).get("work"))
        assertEquals(LockResult.Erased, ask { a, done -> lock.confirm(a, "Sample", done) })
        assertEquals("the next question looks twice itself", 3, looks.count)
        allWent("the next question")
    }

    /** Closed in the pause again and again: nothing opens and nothing is confirmed. Then the app locks, and its opening question erases after two looks of its own. */
    @Test
    fun closedAgainAndAgainNothingOpensAndTheLockedAppsQuestionErases() {
        val looks = keySays(destroyed(), destroyed())
        Session.open(dataKey.copyOf())
        val answers = mutableListOf<LockResult>()
        for (time in 1..3) {
            val close = lock.confirm(screen.get(), "Sample") { answers += it }
            idleMainLooper()
            close()
            pausePasses()
            assertEquals("closed $time times", List<LockResult>(time) { LockResult.Cancelled }, answers)
            assertEquals("closed $time times: one look each", time, looks.count)
            assertFalse("closed $time times", prompt())
        }
        Session.lock()
        nothingWent("only closed so far")
        assertEquals(LockResult.Erased, ask(lock::open))
        assertEquals("the opening question looks twice itself", 5, looks.count)
        assertFalse(Session.isOpen)
        allWent("the locked app's question")
    }

    /** The background sending's look, (a) to (d): there, no answer, gone, and a fault that is not looked at again. */
    @Test
    fun theBackgroundLookAsksTwiceBeforeAKeyCountsAsDestroyed() {
        val fault = ProviderException("no answer")
        for ((says, expected) in listOf<Pair<Pair<Exception, Exception?>, Pair<Boolean?, Int>>>(
            (destroyed() to null) to (true to 2), (destroyed() to fault) to (null to 2), (destroyed() to destroyed()) to (false to 2), (fault to null) to (null to 1),
        )) {
            val looks = keySays(says.first, says.second)
            assertEquals("$says", expected.first, SendJob.lockKeyNow(app))
            assertEquals("$says", expected.second, looks.count)
            nothingWent("$says")
        }
    }

    /** The lock's key was made anew before the second look (played here at the first one): not looked at again, nothing decided. */
    @Test
    fun theBackgroundLookDecidesNothingWhenTheKeyChangedInThePause() {
        val looks = PlayedKeys.Looks()
        PlayedKeys.holds = { keyThat { looks.now(); lockFile.edit().putString(PhoneLock.WRAPPED, "another").commit(); destroyed() } }
        assertNull(SendJob.lockKeyNow(app))
        assertEquals(1, looks.count)
    }

    /** Android's own word that the key is corrupted and cannot be recovered: gone, as a destroyed one. */
    @Test
    fun aKeyDamagedForGoodErasesWhenTheAppLooksForIt() =
        reallyGone("damaged", { throw PlayedKeys.fault(PlayedKeys.DAMAGED) }) { assertEquals(KeyState.LOST, lock.state()) }

    @Test
    fun aKeyDamagedForGoodErasesAtTheFingerprintQuestion() =
        reallyGone("damaged", { throw PlayedKeys.fault(PlayedKeys.DAMAGED) }) { assertEquals(LockResult.Erased, ask(lock::open)) }

    /** Only that one code: every other the store or the chip can give, and numbers nobody knows, erase nothing. */
    @Test
    fun everyOtherCodeOfTheKeyStoreErasesNothing() {
        val seen = sortedSetOf<Int>()
        for (code in (-110..40) + listOf(-1000, 9999) - PlayedKeys.DAMAGED) {
            val fault = PlayedKeys.fault(code)
            seen += (fault.cause as android.security.KeyStoreException).numericErrorCode
            PlayedKeys.holds = { throw fault }
            assertEquals("code $code", KeyState.PRESENT, lock.state())
            assertEquals("code $code", RESTART, sentence())
            nothingWent("code $code")
        }
        // The public codes these are (android.security.KeyStoreException): the corrupted key's is not among them, the passing ones are.
        assertFalse(android.security.KeyStoreException.ERROR_KEY_CORRUPTED in seen)
        assertEquals("$seen", setOf(
            android.security.KeyStoreException.ERROR_USER_AUTHENTICATION_REQUIRED, android.security.KeyStoreException.ERROR_KEYSTORE_UNINITIALIZED,
            android.security.KeyStoreException.ERROR_INTERNAL_SYSTEM_ERROR, android.security.KeyStoreException.ERROR_PERMISSION_DENIED,
            android.security.KeyStoreException.ERROR_KEY_DOES_NOT_EXIST, android.security.KeyStoreException.ERROR_ID_ATTESTATION_FAILURE,
            android.security.KeyStoreException.ERROR_KEYMINT_FAILURE, android.security.KeyStoreException.ERROR_KEYSTORE_FAILURE,
            android.security.KeyStoreException.ERROR_UNIMPLEMENTED, android.security.KeyStoreException.ERROR_INCORRECT_USAGE,
            android.security.KeyStoreException.ERROR_KEY_NOT_TEMPORALLY_VALID, android.security.KeyStoreException.ERROR_KEY_OPERATION_EXPIRED,
        ), seen.filter { it < 16 }.toSet())
        opensAgain("the store answers again")
    }

    /** An error that is not the key store's own, whatever it carries, is never that word. */
    @Test
    fun anErrorThatIsNotTheKeyStoresOwnErasesNothing() {
        val damaged = PlayedKeys.fault(PlayedKeys.DAMAGED).cause!!
        for (fault in listOf(
            ProviderException("a provider's error"), ProviderException("a provider's error", damaged), java.security.KeyStoreException(damaged),
            java.security.UnrecoverableKeyException("other cause").initCause(ProviderException("a provider's error", damaged)),
            java.security.UnrecoverableKeyException("other cause").initCause(java.security.KeyStoreException("7")),
        )) {
            PlayedKeys.holds = { throw fault }
            assertEquals("$fault", KeyState.PRESENT, lock.state())
            assertEquals("$fault", RESTART, sentence())
            nothingWent("$fault")
        }
    }

    /** Below Android 13 no public code can be read, so the same error is a passing fault there (Android 10 here). */
    @Test
    @Config(sdk = [29])
    fun beforeAndroid13TheSameErrorErasesNothing() {
        PlayedKeys.holds = { throw PlayedKeys.fault(PlayedKeys.DAMAGED) }
        assertEquals(KeyState.PRESENT, lock.state())
        assertEquals(RESTART, sentence())
        assertNull(SendJob.lockKeyNow(app))
        nothingWent("Android 10")
    }

    /** Only the version number is set, on Android 15's own parts: this proves the app's version line, not the real Android 12L or 13. */
    private fun asAndroid(version: Int, look: () -> Unit) {
        val real = Build.VERSION.SDK_INT
        ReflectionHelpers.setStaticField(Build.VERSION::class.java, "SDK_INT", version)
        try {
            assertEquals("the version is played", version, Build.VERSION.SDK_INT)
            look()
        } finally {
            ReflectionHelpers.setStaticField(Build.VERSION::class.java, "SDK_INT", real)
        }
    }

    /** The last version below the line (12L is 32): a passing fault. */
    @Test
    fun onAndroid12LTheDamagedAnswerErasesNothing() = asAndroid(32) {
        PlayedKeys.holds = { throw PlayedKeys.fault(PlayedKeys.DAMAGED) }
        assertEquals(KeyState.PRESENT, lock.state())
        assertEquals(RESTART, sentence())
        assertNull(SendJob.lockKeyNow(app))
        nothingWent("Android 12L")
    }

    /** The first version above it (13 is 33): gone. */
    @Test
    fun onAndroid13TheDamagedAnswerErases() = asAndroid(33) {
        PlayedKeys.holds = { throw PlayedKeys.fault(PlayedKeys.DAMAGED) }
        assertEquals("the background look", false, SendJob.lockKeyNow(app))
        assertEquals(LockResult.Erased, ask(lock::open))
        allWent("Android 13")
        assertEquals(KeyState.LOST, lock.state())
    }

    /** However many questions get no answer, and however long: the one short sentence and no button, nothing is erased, and the key still opens. */
    @Test
    fun aStoreThatStaysSilentKeepsTheShortSentenceAndNothingIsErased() {
        for (silent in listOf<(String) -> Key?>({ throw PlayedKeys.fault() }, { keyThat { ProviderException("no answer") } })) {
            PlayedKeys.holds = silent
            repeat(12) {
                restartOnlyAfterAQuestion("question ${it + 1}")
                assertEquals("the app's own look between the questions changes nothing", KeyState.PRESENT, lock.state())
                minutesPass(60)
            }
            restartOnlyAfterAQuestion("at a confirmation") { a, done -> lock.confirm(a, "Sample", done) }
            nothingWent("silent")
            opensAgain("the store answers again")
            Session.lock()
            screen.get().supportFragmentManager.fragments.forEach { screen.get().supportFragmentManager.beginTransaction().remove(it).commitNow() }
        }
    }

    /** The background sending's own look ([SendJob.lockKeyNow]): a key that is gone answers false, however the store says it. */
    @Test
    fun theBackgroundLookSaysGoneOnlyForAKeyThatIsGone() {
        assertEquals("there", true, SendJob.lockKeyNow(app))
        for ((why, answer) in listOf<Pair<String, (String) -> Key?>>(
            "destroyed" to { throw PlayedKeys.destroyed() }, "not found" to { null }, "damaged" to { throw PlayedKeys.fault(PlayedKeys.DAMAGED) },
            "destroyed at its use" to { keyThat { KeyPermanentlyInvalidatedException() } },
        )) {
            PlayedKeys.holds = answer
            assertEquals(why, false, SendJob.lockKeyNow(app))
        }
    }

    /** And a fault answers null (asked again later), also after a first look that found nothing; found at the second look: there. */
    @Test
    fun theBackgroundLookSaysNothingOnAFault() {
        for (fault in faults) {
            PlayedKeys.holds = { throw fault }
            assertNull("$fault", SendJob.lockKeyNow(app))
        }
        PlayedKeys.holds = { keyThat { ProviderException("no answer") } }
        assertNull("no answer at its use", SendJob.lockKeyNow(app))
        for ((second, says) in listOf<Pair<(String) -> Key?, Boolean?>>({ _: String -> throw PlayedKeys.fault() } to null, ::healthy to true)) {
            var looks = 0
            PlayedKeys.holds = { if (looks++ == 0) null else second(it) }
            assertEquals(says, SendJob.lockKeyNow(app))
        }
        nothingWent("the background look")
    }

    /** A fault first, and then the key is really gone: it is erased then. */
    @Test
    fun aFaultDoesNotHideAKeyThatIsReallyGone() {
        PlayedKeys.holds = { throw PlayedKeys.fault() }
        assertEquals(KeyState.PRESENT, lock.state())
        nothingWent("the fault")
        reallyGone("then destroyed", { throw PlayedKeys.destroyed() }) { assertEquals(KeyState.LOST, lock.state()) }
    }

    /** Below Android 12 "not found" is no answer, however often and however long: nothing goes by itself, and the way out is there only after the phone was started again. */
    @Test
    fun belowAndroid12AKeyNotFoundNeverErasesByItself() {
        for (version in listOf(28, 29, 30)) onAndroid(version) {
            val why = "Android $version"
            PlayedKeys.holds = { null }
            assertFalse(why, lock.silent)
            assertEquals(why, KeyState.PRESENT, lock.state())
            assertTrue("$why: the page says it from the first look on", lock.silent)
            repeat(5) {
                val next = PhoneLock(app) // a new start of the app is no restart of the phone
                assertEquals(why, KeyState.PRESENT, next.state())
                assertFalse(why, next.offered)
                restartOnlyAfterAQuestion(why)
                minutesPass(24 * 60)
            }
            boots(6)
            assertEquals(why, KeyState.PRESENT, PhoneLock(app).run { state().also { assertTrue("$why: the first look is still known", offered) } })
            offeredAfterAQuestion("$why, after a restart")
            assertFalse("$why: no question was opened", prompt())
            nothingWent(why)
            PlayedKeys.holds = ::healthy
            ask(lock::open)
            assertFalse("$why: the store answers, the offer goes", lock.silent || lock.offered)
            boots(5)
            screen.get().supportFragmentManager.fragments.forEach { screen.get().supportFragmentManager.beginTransaction().remove(it).commitNow() }
        }
        opensAgain("the store answers again")
    }

    /** From Android 12 on two looks that find nothing mean lost, as before. */
    @Test
    fun fromAndroid12AKeyNotFoundTwiceIsLost() = onAndroid(31) {
        PlayedKeys.holds = { null }
        assertEquals(KeyState.LOST, lock.state())
        allWent("Android 12")
    }

    /** What the store calls destroyed is gone below Android 12 too, wherever it is said: a new fingerprint erases as before. */
    @Test
    fun belowAndroid12ADestroyedKeyStillErases() {
        for ((why, answer) in listOf<Pair<String, (String) -> Key?>>(
            "destroyed" to { throw PlayedKeys.destroyed() }, "destroyed at its use" to { keyThat { KeyPermanentlyInvalidatedException() } },
        )) onAndroid(30) {
            aPhoneInUse()
            PlayedKeys.holds = answer
            assertEquals("$why: the background look", false, SendJob.lockKeyNow(app))
            assertEquals(why, LockResult.Erased, ask(lock::open))
            allWent(why)
            assertEquals(why, KeyState.LOST, lock.state())
            lock.forgetLoss()
        }
        onAndroid(30) {
            aPhoneInUse()
            var looks = 0
            PlayedKeys.holds = { if (looks++ == 0) null else throw PlayedKeys.destroyed() }
            assertEquals("not found, then destroyed", KeyState.LOST, lock.state())
            allWent("not found, then destroyed")
        }
    }

    /** The set misses erase while the key is not found, and an erase the app was stopped in is finished at the next look. */
    @Test
    fun belowAndroid12TheLastMissErasesAndAnEraseCutShortIsFinished() = onAndroid(30) {
        PlayedKeys.holds = { null }
        repeat(SettingsInUse.now.lockMisses - 1) { assertFalse(lock.countMiss()) }
        nothingWent("before the last miss")
        Safe.wipeFault = { error("the app was stopped here") }
        try {
            assertTrue(runCatching { lock.countMiss() }.isFailure)
        } finally {
            Safe.wipeFault = {}
        }
        assertTrue("cut short: the work is still there", "work" in Safe(app).names())
        assertEquals("the background sending takes it for gone", false, SendJob.lockKeyNow(app))
        val next = PhoneLock(app)
        assertEquals(KeyState.LOST, next.state())
        assertEquals("the real reason stays", KeyLoss.MISSES, next.loss)
        assertTrue(Safe(app).names().isEmpty())
        assertFalse(chatFile.exists())
        assertFalse(SignupStore(app).enrolled)
    }

    /** "Set up again" erases everything, by the person's choice only, and nothing while the key store answers. */
    @Test
    fun setUpAgainErasesOnlyWhileItIsOffered() {
        lock.setUpAgain()
        nothingWent("not offered")
        onAndroid(30) {
            PlayedKeys.holds = { null }
            assertEquals(KeyState.PRESENT, lock.state())
            lock.setUpAgain()
            nothingWent("the phone was not started again")
            boots(6)
            assertEquals(KeyState.PRESENT, lock.state())
            lock.setUpAgain()
            assertEquals(KeyLoss.SET_UP_AGAIN, lock.loss)
            assertEquals(KeyState.LOST, lock.state())
            assertFalse("no offer is left", lock.silent || lock.offered)
            assertTrue("the face check is offered for the lost sign-in key", lock.lostEnrolled)
            assertEquals(emptySet<String>(), PlayedKeys.names.toSet())
            assertTrue(Safe(app).names().isEmpty())
            assertFalse(chatFile.exists())
            assertFalse(SignupStore(app).enrolled)
        }
    }

    /** One look without an answer, then the key is there again: the person's yes to the warning erases nothing, and the offer ends. */
    @Test
    fun setUpAgainAsksTheStoreOnceMoreAndKeepsAKeyThatIsThere() = onAndroid(29) {
        PlayedKeys.holds = { null }
        lock.state()
        boots(6)
        lock.state()
        assertTrue("offered", lock.offered)
        PlayedKeys.holds = ::healthy
        lock.setUpAgain()
        nothingWent("the key is there again")
        assertNull(lock.loss)
        assertFalse("the offer ended", lock.silent || lock.offered)
        opensAgain("the normal question")
    }

    /** A later look that finds the key ends the offer without any tap; the next silence needs a restart of its own. */
    @Test
    fun aLookThatFindsTheKeyEndsTheOffer() = onAndroid(29) {
        PlayedKeys.holds = { null }
        lock.state()
        boots(6)
        lock.state()
        assertTrue("offered", lock.offered)
        PlayedKeys.holds = ::healthy
        assertEquals(KeyState.PRESENT, lock.state())
        assertFalse(lock.silent || lock.offered)
        PlayedKeys.holds = { null }
        lock.state()
        assertFalse("the old first look is forgotten", lock.offered)
        boots(7)
        lock.state()
        assertTrue(lock.offered)
    }

    /** A boot count that cannot be read is never taken for a restart, at the first look or later. */
    @Test
    fun withoutAKnownBootCountNothingIsOffered() = onAndroid(30) {
        PlayedKeys.holds = { null }
        boots(-1)
        repeat(3) { lock.state(); assertFalse("never known", lock.offered) }
        boots(6)
        lock.state()
        assertFalse("known now, but not from before", lock.offered)
        boots(-1)
        lock.state()
        assertFalse("not known now", lock.offered)
        lock.setUpAgain()
        nothingWent("no known boot count")
        boots(7)
        lock.state()
        assertTrue("both known", lock.offered)
    }

    /** Below Android 12 an open app locks at the first look that does not find the lock's key, and erases nothing. */
    @Test
    fun belowAndroid12AnOpenAppLocksWhenItsKeyIsNotFound() {
        val looks = listOf<Pair<String, () -> Any?>>(
            "coming back" to { lock.state() },
            "a decision" to { ask { a, done -> lock.confirm(a, "Sample", done) } },
            "the background sending" to { SendJob.lockKeyNow(app) },
        )
        for (version in listOf(28, 29, 30)) for ((why, look) in looks) onAndroid(version) {
            Session.open(dataKey.copyOf())
            for (stays in listOf<(String) -> Key?>({ throw PlayedKeys.fault() }, { throw ProviderException("no answer") }, ::healthy)) {
                PlayedKeys.holds = stays
                if (why != "a decision" || stays != ::healthy) look()
                assertTrue("$why, Android $version: a passing fault or a found key leaves it open", Session.isOpen)
            }
            var first = true
            PlayedKeys.holds = { if (first) null.also { first = false } else healthy(it) }
            if (why != "a decision") look()
            assertTrue("$why, Android $version: found at the second look", Session.isOpen)
            PlayedKeys.holds = { null }
            look()
            nothingWent("$why, Android $version") // locked, and everything is kept
        }
        opensAgain("the key is there again")
    }

    /**
     * The background sending's own thread locks the app while a screen is being drawn (the drawing sees Compose's state as it was
     * when it began): nothing gets the overwritten key, and what is kept is not taken for damaged, then or after the next opening.
     */
    @Test
    fun aLockFromAnotherThreadWhileDrawingGivesNoOverwrittenKey() = onAndroid(30) {
        OutboxStoreTest.newStore()
        Session.open(dataKey.copyOf())
        // Sealed with the open key, so only another key could not open it.
        assertTrue(Safe(app).put("outbox", "{\"items\":[],\"told\":[]}"))
        assertFalse("readable before", OutboxStore.of(app).unreadable)
        OutboxStore.dropMemory()
        val drawing = androidx.compose.runtime.snapshots.Snapshot.takeSnapshot()
        try {
            drawing.enter {
                assertTrue(Session.isOpen)
                PlayedKeys.holds = { null }
                val job = kotlin.concurrent.thread { SendJob.lockKeyNow(app) }
                job.join(10_000)
                assertFalse("the job is done", job.isAlive)
                assertNull("no key at all, never an overwritten one", Session.withKey { it.toList() })
                assertFalse(Session.isOpen)
                assertNull(Safe(app).get("work"))
                assertFalse("locked is not damaged", OutboxStore.of(app).unreadable)
            }
        } finally {
            drawing.dispose()
        }
        assertNull("nothing was erased", lock.loss)
        assertEquals(setOf("work", "outbox"), Safe(app).names())
        Session.open(dataKey.copyOf())
        assertFalse("nothing wrong is remembered", OutboxStore.of(app).unreadable)
        assertEquals("not sent yet", Safe(app).get("work"))
        OutboxStoreTest.newStore()
    }

    /** Only the lock's own key: a sign-in key that is not found locks nothing. */
    @Test
    fun anotherKeyNotFoundLeavesTheAppOpen() = onAndroid(30) {
        Session.open(dataKey.copyOf())
        PlayedKeys.holds = { null }
        assertTrue(runCatching { ChipKey.held(AppKey.PREFIX + "x") }.isFailure)
        assertTrue(Session.isOpen)
    }

    /** After the restart only "not found" offers the button: a store that fails with an error says nothing of the key. */
    @Test
    fun aFaultAfterTheRestartOffersNothing() = onAndroid(30) {
        PlayedKeys.holds = { throw PlayedKeys.fault() }
        lock.state()
        boots(6)
        PlayedKeys.holds = { null }
        lock.state()
        assertFalse("a fault before the restart is not \"not found\"", lock.offered)
        boots(7)
        PlayedKeys.holds = { throw PlayedKeys.fault() }
        restartOnlyAfterAQuestion("a fault after the restart")
        PlayedKeys.holds = { null }
        lock.state()
        assertTrue("still not found after a restart", lock.offered)
        PlayedKeys.holds = { throw PlayedKeys.fault() }
        lock.setUpAgain()
        nothingWent("a fault at the tap")
        assertFalse(lock.offered)
    }

    /** The button is for Android 9 to 11 only: from 12 on no fault offers it, also after a restart. */
    @Test
    fun setUpAgainIsOfferedBelowAndroid12Only() {
        PlayedKeys.holds = { throw PlayedKeys.fault() }
        onAndroid(31) {
            lock.state()
            boots(6)
            repeat(5) { restartOnlyAfterAQuestion("Android 12"); minutesPass(10) }
            lock.setUpAgain()
            nothingWent("Android 12")
            assertNull(lock.loss)
        }
        onAndroid(30) {
            PlayedKeys.holds = { null }
            lock.state()
            boots(7)
            offeredAfterAQuestion("Android 11")
        }
    }

    /** Below Android 12 a key that is found but gives no answer when it is used: the short sentence and no button, however long. */
    @Test
    fun belowAndroid12AKeyThatIsFoundButNeverAnswersGetsNoButton() = onAndroid(30) {
        PlayedKeys.holds = { keyThat { ProviderException("no answer") } }
        repeat(5) { restartOnlyAfterAQuestion("found, no answer"); lock.state(); boots(6 + it); minutesPass(10) }
        nothingWent("found, no answer")
    }

    /** A data key that does not open after the match, each time: trying again may be enough, nothing is erased, the misses stay as they were. */
    @Test
    fun aDataKeyThatNeverOpensAfterTheMatchErasesNothing() {
        lock.countMiss()
        fun opened(): String? {
            var answer: LockResult? = null
            lock.open(screen.get()) { answer = it }
            idleMainLooper()
            assertNull("the question is open", answer)
            match()
            screen.get().supportFragmentManager.fragments.forEach { screen.get().supportFragmentManager.beginTransaction().remove(it).commitNow() }
            return (answer as? LockResult.Trouble)?.sentence
        }
        val wrong = SecretKeySpec(ByteArray(32) { 99 }, "AES") // found and ready, but it opens nothing
        PlayedKeys.holds = { wrong }
        repeat(5) { assertEquals(NOT_OPENED, opened()); minutesPass(10) }
        nothingWent("never opened")
        assertEquals("no miss more or less", 1, lock.misses)
        assertFalse(lock.silent)
        opensAgain("the chip opens it")
        assertEquals(0, lock.misses)
    }

    /** A chip that fails after the match: trying again may be enough. */
    @Test
    fun aChipThatFailsAfterTheMatchSaysTryAgain() {
        val asked = androidx.biometric.BiometricPrompt.CryptoObject(javax.crypto.Cipher.getInstance("AES/ECB/PKCS5Padding"))
        assertEquals(NOT_OPENED, (PhoneLock.answer(asked, asked) { error("no answer") } as LockResult.Trouble).sentence)
    }

    /** A sign-out's wipe needs nothing of a key that is not found; a chip that also refuses the deletion leaves it unfinished, with the work gone all the same. */
    @Test
    fun belowAndroid12ASignOutsWipeWorksWhileTheKeyIsNotFound() = onAndroid(30) {
        for (refuses in listOf(false, true)) {
            aPhoneInUse()
            PlayedKeys.holds = { null }
            if (refuses) PlayedKeys.silent = setOf(PhoneLock.ALIAS)
            assertEquals(KeyState.PRESENT, lock.state())
            assertEquals("refuses: $refuses", !refuses, lock.forget())
            assertTrue(Safe(app).names().isEmpty())
            assertFalse(chatFile.exists())
            assertEquals(KeyState.NONE, lock.state())
            assertNull(lock.loss)
        }
        PlayedKeys.silent = emptySet()
        assertTrue("the next run finishes", lock.forget())
        assertEquals(emptySet<String>(), PlayedKeys.names.toSet())
    }

    /** The screen's own lock object forgets the offer when a sign-out took the key through the account's. */
    @Test
    fun theOfferEndsWithASignOut() = onAndroid(30) {
        PlayedKeys.holds = { null }
        lock.state()
        boots(6)
        lock.state()
        assertTrue(lock.offered)
        assertTrue(PhoneLock(app).forget())
        assertEquals(KeyState.NONE, lock.state())
        assertFalse(lock.silent || lock.offered)
    }

    /** A whole pass of the background job: below Android 12 a lock key that is not found sends nothing and empties nothing; one that is gone empties its store. */
    @Test
    fun theJobKeepsItsStoreWhileTheLocksKeyIsNotFoundBelowAndroid12() {
        val before = SendJob.lockKey
        SendJob.lockKey = SendJob::lockKeyNow
        val notFound: (String) -> Key? = { null }
        val destroyed: (String) -> Key? = { throw PlayedKeys.destroyed() }
        try {
            for ((version, answer, kept) in listOf(Triple(28, notFound, true), Triple(30, notFound, true), Triple(30, destroyed, false), Triple(31, notFound, false))) onAndroid(version) {
                val why = "Android $version, kept: $kept"
                assertTrue(why, SendSafe.ready(app))
                assertTrue(why, SendBox.keepToken(app, com.example.erp.core.SendToken("T".repeat(43), "a@example.com", System.currentTimeMillis())))
                PlayedKeys.holds = answer
                assertEquals(why, if (kept) com.example.erp.core.PassEnd.AGAIN else com.example.erp.core.PassEnd.DONE, SendJob.runOnce(app))
                assertEquals(why, kept, SendBox.token(app) != null)
            }
        } finally {
            SendJob.lockKey = before
            SendSafe.wipe(app)
        }
    }

    /** The background look on every version: only "not found" at both looks differs. */
    @Test
    fun belowAndroid12NotFoundIsNoAnswerToTheBackgroundLook() {
        for (version in listOf(28, 30, 31, 35)) onAndroid(version) {
            PlayedKeys.holds = { null }
            assertEquals("not found, Android $version", if (version < 31) null else false, SendJob.lockKeyNow(app))
            for ((why, second) in listOf<Pair<String, (String) -> Key?>>("destroyed" to { throw PlayedKeys.destroyed() }, "there" to ::healthy)) {
                var looks = 0
                PlayedKeys.holds = { if (looks++ == 0) null else second(it) }
                assertEquals("not found, then $why, Android $version", why == "there", SendJob.lockKeyNow(app))
            }
        }
        nothingWent("the background look")
        lockFile.edit().putString(PhoneLock.WRAPPED, "").commit()
        PlayedKeys.holds = { null }
        onAndroid(30) { assertEquals("nothing is locked by it", false, SendJob.lockKeyNow(app)) }
    }

    /** The misses in a row still erase the key, also while the store gives no key out. */
    @Test
    fun theLastMissStillErasesWhileTheStoreDoesNotAnswer() {
        PlayedKeys.holds = { throw PlayedKeys.fault() }
        repeat(SettingsInUse.now.lockMisses - 1) { assertFalse(lock.countMiss()) }
        nothingWent("before the last miss")
        assertTrue(lock.countMiss())
        assertEquals(KeyLoss.MISSES, lock.loss)
        assertTrue(Safe(app).names().isEmpty())
    }

    private companion object {
        const val RESTART = "Restart your phone."
        const val NOT_OPENED = "The phone's secure chip did not answer. Try again."
    }
}
